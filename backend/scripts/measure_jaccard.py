"""S3 끝 기준 측정: 같은 조건 5쌍 Jaccard 평균(≤0.5), 조건이 다른 3쌍 Jaccard(≤0.3), 지어낸 ID 0, 첫 place 시간.

  가짜(기본, 네트워크 없음): python -X utf8 scripts/measure_jaccard.py
      → 프롬프트를 읽는 가짜 LLM + fixture 저장소(손으로 만든 36곳) + 가짜 구글. 값은 대표성 없음(흐름 확인용)
  실제(유료, 민규 승인 후): python -X utf8 scripts/measure_jaccard.py --live --live-embed --total 20 --max-calls 40
      → Claude(Haiku 5.5, D-041) + DB 저장소(DATABASE_URL) + Voyage 임베딩(VOYAGE_API_KEY, R1부터 --live에 필수:
        빠지면 DB의 voyage-4 벡터를 못 읽어 MMR이 꺼진 채 잰다) + 가짜 구글 응답(A-1). rec_log에 is_test=true로 남고
        서비스 일일 상한(DAILY_REC_CAP)에는 세지 않는다. 시험 호출 상한은 --max-calls(이 스크립트 안 카운터)

실행 계획(--total 20): 기준 조건 6회(연속 5쌍) + 다른 조건 3개 각 1회(기준 1회차와 짝) + 나머지는 조건을 돌아가며.
Jaccard는 고른 장소(picked_ids) 집합으로 계산하고, A-7에 따라 AI 대체(fallback)가 없는 실행끼리의 쌍만 센다.
키·DB 주소는 환경변수 또는 backend/.env에서 읽고 출력하지 않는다.
"""
import argparse
import asyncio
import contextlib
import os
import statistics
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from app import embed, llm, pipeline  # noqa: E402
from app.db import env_file_value  # noqa: E402
from app.contract import RouteRequest  # noqa: E402
from app.repo import FIXTURE_PATH, FixtureRepository  # noqa: E402

BASE = dict(duration="full", start_point="namba", budget="mid", companion="friends",
            themes=["sight", "food", "cafe"], lesser_known="mid")
VARIANTS = [
    dict(BASE, themes=["food", "cafe"], start_point="umeda"),
    dict(BASE, themes=["sight", "food"], budget="low", companion="family"),
    dict(BASE, lesser_known="high", duration="half", companion="couple"),
]
SAME_RUNS = 6
CALLS_PER_RUN = 2  # 한 회차 최대 Claude 호출(검증 재시도 포함)


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def plan_runs(total: int) -> tuple[list[dict], list[tuple[int, int]], list[tuple[int, int]]]:
    runs = [BASE] * SAME_RUNS + VARIANTS
    same = [(i, i + 1) for i in range(SAME_RUNS - 1)]
    diff = [(0, SAME_RUNS + k) for k in range(len(VARIANTS))]
    cycle = [BASE] + VARIANTS
    while len(runs) < total:
        runs.append(cycle[len(runs) % len(cycle)])
    return runs[:total], same, diff  # total이 9보다 작으면 범위 밖 쌍은 보고에서 빠진다


class BudgetExceeded(Exception):
    pass


class CountingLLM:
    """시험용 Claude 호출 카운터(A-1). 서비스 일일 상한과 따로 센다."""

    def __init__(self, inner, max_calls: int) -> None:
        self.inner, self.max_calls, self.calls = inner, max_calls, 0
        self.last_usage = None
        self.last_usage_partial = False

    async def stream(self, model, system, user):
        self.last_usage, self.last_usage_partial = None, False  # 상한에 걸려도 앞 시도 사용량이 다시 더해지지 않게
        if self.calls >= self.max_calls:
            raise BudgetExceeded
        self.calls += 1
        try:
            # 바깥이 닫히면 안쪽(AnthropicLLM)도 바로 닫아 끊긴 데까지의 사용량을 그 시도에 남기게
            async with contextlib.aclosing(self.inner.stream(model, system, user)) as inner:
                async for chunk in inner:
                    yield chunk
        finally:  # 실패해도 쓴 토큰은 센다
            self.last_usage = self.inner.last_usage
            self.last_usage_partial = getattr(self.inner, "last_usage_partial", False)  # 끊긴 스트림 사용량도 파이프라인이 더하게


class RecordingRepo:
    """저장소를 감싸 rec_log 행을 모은다(실제 모드는 DB에도 is_test=true로 저장)."""

    def __init__(self, inner) -> None:
        self.inner, self.recs = inner, []

    def cities(self):
        return self.inner.cities()

    def places(self, city):
        return self.inner.places(city)

    def stations(self, city):
        return self.inner.stations(city)

    def place_vectors(self, city, model):
        return self.inner.place_vectors(city, model)

    def save_rec_log(self, rec):
        self.recs.append(rec)
        self.inner.save_rec_log(rec)


def env_value(name: str) -> str | None:
    return os.environ.get(name, "").strip() or env_file_value(name)


def config_error(msg: str):
    """설정 문제는 종료 코드 2(미달 1과 구분, eval_quality·measure_candidates와 같게)."""
    print(f"[jaccard] 설정 문제: {msg}", file=sys.stderr)
    raise SystemExit(2)


def build(live: bool, max_calls: int, live_embed: bool = False) -> tuple[pipeline.Services, CountingLLM, RecordingRepo]:
    model = llm.MODELS["haiku"]
    if live and not live_embed:
        config_error("--live는 --live-embed와 함께 씁니다(DB 벡터는 voyage-4라 가짜 임베딩이면 MMR이 꺼짐)")
    voyage_key = env_value("VOYAGE_API_KEY") if live_embed else None
    if live_embed and not voyage_key:
        config_error("--live-embed에는 VOYAGE_API_KEY가 필요합니다(환경변수 또는 backend/.env)")
    if live:
        from app.repo import DbRepository
        key, url = env_value("ANTHROPIC_API_KEY"), env_value("DATABASE_URL")
        if not key or not url:
            config_error("ANTHROPIC_API_KEY·DATABASE_URL이 필요합니다(환경변수 또는 backend/.env)")
        inner_llm, repo, label = llm.AnthropicLLM(api_key=key), DbRepository(url), model.model_id
    else:
        inner_llm, repo, label = llm.PromptFakeLLM(), FixtureRepository(FIXTURE_PATH), "fake"
    counting, recording = CountingLLM(inner_llm, max_calls), RecordingRepo(repo)
    embedder = embed.VoyageEmbedder(voyage_key) if live_embed else embed.FakeEmbedder()
    svc = pipeline.Services(repo=recording, llm=counting, model=model, llm_label=label, embedder=embedder,
                            embed_settings=embed.EmbedSettings(mode="live" if live_embed else "fake"))
    return svc, counting, recording


async def run_all(svc: pipeline.Services, counting: CountingLLM, conditions: list[dict]) -> tuple[list, bool]:
    recs, stopped = [], False
    for i, cond in enumerate(conditions):
        if counting.max_calls - counting.calls < CALLS_PER_RUN:  # 재시도 몫이 없으면 AI 대체가 되니 미리 멈춤
            stopped = True
            break
        # seed = 회차 번호(재현 가능, 같은 조건이라도 회차마다 후보가 달라진다)
        async for _ in pipeline.run_route(RouteRequest(**cond, seed=i), svc, is_test=True):
            pass
        recs.append(svc.repo.recs[-1])
    return recs, stopped


def fmt(x, digits=2):
    return "—" if x is None else f"{x:.{digits}f}"


def report(recs: list[dict], same: list, diff: list, counting: CountingLLM, model: llm.ModelConfig,
           live: bool, stopped: bool) -> bool:
    """출력하고, 끝 기준(유효 쌍이 다 있고 ≤0.5·≤0.3·지어낸 ID 0)을 모두 넘으면 True."""
    ok = [r["status"] == "done" and r["fallback_reason"] is None for r in recs]

    def pair_values(pairs):
        return [jaccard(set(recs[a]["picked_ids"]), set(recs[b]["picked_ids"]))
                for a, b in pairs if b < len(recs) and ok[a] and ok[b]]

    same_v, diff_v = pair_values(same), pair_values(diff)
    fabricated = sum(r["meta"]["invalid_aliases"] for r in recs)
    firsts = [r["first_place_ms"] for r in recs if r["first_place_ms"] is not None]
    ratios = [r["meta"]["community_pick_ratio"] for r in recs if r["meta"]["community_pick_ratio"] is not None]
    tokens = {k: sum(r["tokens"][k] for r in recs) for k in ("input_tokens", "output_tokens")}
    print(f"모드: {'실제 Claude(' + model.model_id + ') + DB + 가짜 구글' if live else '가짜(대표성 없음)'}")
    if stopped:
        print(f"시험 호출 상한 {counting.max_calls}회에 닿아 {len(recs)}회에서 멈춤")
    print(f"실행 {len(recs)}회 · 오류 {sum(r['status'] == 'error' for r in recs)}회 · "
          f"AI 대체 {sum(r['fallback_reason'] is not None for r in recs)}회")
    mean_same = statistics.mean(same_v) if same_v else None
    print(f"같은 조건 Jaccard 평균: {fmt(mean_same)} ({len(same_v)}/{len(same)}쌍, 기준 ≤0.5)")
    print(f"다른 조건 Jaccard: {', '.join(fmt(v) for v in diff_v) or '—'} ({len(diff_v)}/{len(diff)}쌍, 기준 각 ≤0.3)")
    print(f"지어낸 ID: {fabricated}개 / {len(recs)}회 (기준 0)")
    print(f"첫 place(서버 안, 배포 지연 제외): p50 {fmt(statistics.median(firsts) / 1000 if firsts else None)}초 · "
          f"최대 {fmt(max(firsts) / 1000 if firsts else None)}초")
    print(f"lesser_known=high community_pick 비율: {', '.join(fmt(x) for x in ratios) or '—'}")
    print(f"Claude 호출 {counting.calls}회 · 토큰 입력 {tokens['input_tokens']} / 출력 {tokens['output_tokens']}"
          f" · 비용 약 ${model.cost(tokens) if live else 0:.4f}")
    passed = (len(same_v) == len(same) and len(diff_v) == len(diff) and mean_same <= 0.5
              and all(v <= 0.3 for v in diff_v) and fabricated == 0)
    print(f"판정: {'통과' if passed else '미달'}(첫 place ≤15초는 배포 주소에서 따로 잰다)")
    return passed


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--fake", action="store_true", help="기본값. 네트워크 없음")
    mode.add_argument("--live", action="store_true", help="실제 Claude 호출(유료, 승인 후)")
    p.add_argument("--total", type=int, default=20, help="실행 수(기본 20, 최소 9 권장)")
    p.add_argument("--live-embed", action="store_true",
                   help="Voyage 메모 임베딩·DB voyage-4 벡터(--live에 필수, VOYAGE_API_KEY)")
    p.add_argument("--max-calls", type=int, default=40, help="시험용 Claude 호출 상한(재시도 포함)")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    svc, counting, recording = build(args.live, args.max_calls, args.live_embed)
    conditions, same, diff = plan_runs(args.total)
    recs, stopped = asyncio.run(run_all(svc, counting, conditions))
    return 0 if report(recs, same, diff, counting, svc.model, args.live, stopped) else 1


if __name__ == "__main__":
    sys.exit(main())
