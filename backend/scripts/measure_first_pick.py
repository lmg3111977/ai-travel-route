"""S1b 측정: Claude가 별칭(c01~c20)으로 몇 초 만에 첫 장소를 고르는지 모델별로 잰다.

  가짜(네트워크 없음): python scripts/measure_first_pick.py --fake
  실제(유료, 민규 승인 후): python scripts/measure_first_pick.py --live --runs 5   → 3모델 × 5회 = 15회 호출

실제 모드는 ANTHROPIC_API_KEY를 환경변수 또는 backend/.env에서 읽는다. 키 값은 어디에도 출력하지 않는다.
모델마다 1회차는 구조화 출력 형식 컴파일 지연이 섞일 수 있어 "첫 호출" 열에 따로 적고 p50·최대·유효율에서 뺀다.
실제 응답은 tests/fixtures/llm/<모델키>-<회차>.json(FakeLLM 형식)으로 저장한다.
"""
import argparse
import asyncio
import json
import os
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

import anthropic  # noqa: E402  (오류 종류 구분용. 가짜 모드에서는 호출하지 않는다)

from app import llm  # noqa: E402
from app.contract import RouteRequest  # noqa: E402

ENV_FILE = BACKEND / ".env"
FIXTURE_DIR = BACKEND / "tests" / "fixtures" / "llm"

# 가짜 후보 20곳(이름은 실제 오사카 지명, 발췌는 손으로 쓴 짧은 설명. 구글 데이터 아님)
_ROWS = [
    ("오사카성", "sight", 1, False, "16세기에 세운 성을 복원한 천수각과 넓은 해자 공원."),
    ("구로몬 시장", "food", 2, False, "해산물과 길거리 음식 가게가 늘어선 지붕 덮인 시장."),
    ("도톤보리", "sight", None, False, "운하를 따라 큰 간판과 식당이 모인 번화가."),
    ("신세카이", "food", 1, False, "쓰텐카쿠 타워 아래 꼬치튀김 가게가 많은 옛 거리."),
    ("나카자키초", "cafe", 2, True, "오래된 목조 주택을 고친 작은 카페와 잡화점 골목."),
    ("우메다 스카이 빌딩", "sight", 2, False, "두 건물을 잇는 공중 정원 전망대."),
    ("시텐노지", "sight", 1, False, "6세기에 세웠다고 전하는 일본에서 오래된 절 가운데 하나."),
    ("호젠지 요코초", "food", 2, True, "이끼 낀 불상 옆 돌길에 작은 음식점이 모인 골목."),
    ("쓰루하시 코리아타운", "food", 1, False, "재일 한국인 상점과 야키니쿠 가게가 많은 동네."),
    ("나카노시마 공원", "sight", None, False, "강 사이 섬에 있는 장미 정원과 산책로."),
    ("호리에", "cafe", 2, False, "편집숍과 카페가 많은 젊은 분위기의 거리."),
    ("덴진바시스지 상점가", "food", 1, False, "일본에서 가장 길다고 알려진 아케이드 상점가."),
    ("스미요시 대사", "sight", None, True, "붉은 아치형 다리로 알려진 오래된 신사."),
    ("가라호리 상점가", "food", 1, True, "전쟁 피해를 덜 입은 옛 골목이 남은 상점가."),
    ("오사카 시립 미술관", "sight", 2, False, "덴노지 공원 안에 있는 동양 미술 중심 미술관."),
    ("기타하마 레트로", "cafe", 2, True, "강변의 오래된 서양식 건물에 들어선 찻집."),
    ("아메리카무라", "cafe", 1, False, "구제 옷 가게와 길거리 간식이 많은 거리."),
    ("오사카 주택 박물관", "sight", 1, True, "에도 시대 오사카 거리를 실내에 재현한 박물관."),
    ("후쿠시마 이자카야 거리", "food", 2, True, "역 고가 아래 작은 이자카야가 이어진 동네."),
    ("니시나리 커피 골목", "cafe", 1, True, "동네 사람이 다니는 오래된 다방이 남은 골목."),
]
FAKE_CANDIDATES = [
    llm.Candidate(alias=alias, name_ko=n, theme=t, price_band=p, lesser_known=lk, excerpt=e)
    for alias, (n, t, p, lk, e) in zip(llm.ALIASES, _ROWS)
]


def fake_request() -> RouteRequest:
    return RouteRequest(duration="full", start_point="namba", budget="mid", companion="friends",
                        themes=["sight", "food", "cafe"], lesser_known="mid")


@dataclass
class RunResult:
    run: int
    first_pick_s: float | None
    total_s: float
    valid: bool
    errors: list[str]
    usage: dict | None
    cost_usd: float | None
    stop_reason: str | None
    chunks: list[str] = field(default_factory=list)


async def run_once(client, cfg: llm.ModelConfig, run: int, req: RouteRequest) -> RunResult:
    parser = llm.PickStreamParser()
    chunks: list[str] = []
    first_pick_s = None
    user = llm.build_user_prompt(FAKE_CANDIDATES, req)
    start = time.perf_counter()
    try:
        async for chunk in client.stream(cfg, llm.SYSTEM_PROMPT, user):
            chunks.append(chunk)
            if parser.feed(chunk) and first_pick_s is None:
                first_pick_s = time.perf_counter() - start
    except anthropic.APIError as e:  # API 오류는 이 회차만 무효로 적고 계속한다. 코드 버그는 잡지 않는다
        return RunResult(run, first_pick_s, time.perf_counter() - start, False,
                         [api_error_text(e)], None, None, None, chunks)
    total_s = time.perf_counter() - start
    usage, stop = client.last_usage, client.last_stop_reason
    try:
        errors = llm.validate_result(json.loads(parser.text), req.duration,
                                     [c.alias for c in FAKE_CANDIDATES])
    except json.JSONDecodeError:
        errors = [f"JSON 아님(stop_reason={stop})"]
    if stop not in ("end_turn", None):
        errors.append(f"stop_reason={stop}")
    cost = cfg.cost(usage) if usage else None
    return RunResult(run, first_pick_s, total_s, not errors, errors, usage, cost, stop, chunks)


def api_error_text(e: "anthropic.APIError") -> str:
    """상태 코드와 서버가 돌려준 오류 종류·메시지만 남긴다(서버 메시지에는 키 값이 없다)."""
    status = getattr(e, "status_code", "")
    err = e.body.get("error", {}) if isinstance(e.body, dict) else {}
    detail = f"{err.get('type', '')} {err.get('message', '')}".strip()
    return " ".join(str(x) for x in ("호출 실패", type(e).__name__, status, detail) if x)


def summarize(runs: list[RunResult]) -> dict:
    first, rest = runs[0], runs[1:]
    ok = [r for r in rest if r.valid]  # 실패·무효 회차는 시간 통계에서 뺀다(빨리 실패한 회차가 수치를 낮추지 않게)
    picks = [r.first_pick_s for r in ok if r.first_pick_s is not None]
    totals = [r.total_s for r in ok]
    costs = [r.cost_usd for r in runs if r.cost_usd is not None]
    return {
        "first_call_first_pick_s": first.first_pick_s,
        "first_call_valid": first.valid,
        "uncosted_runs": sum(r.cost_usd is None for r in runs),  # 도중에 끊겨 usage가 없는 회차(입력은 청구됐을 수 있음)
        "first_pick_p50_s": statistics.median(picks) if picks else None,
        "first_pick_max_s": max(picks) if picks else None,
        "total_p50_s": statistics.median(totals) if totals else None,
        "valid": f"{sum(r.valid for r in rest)}/{len(rest)}",
        "cost_per_run_usd": statistics.mean(costs) if costs else None,
    }


def fixture_record(model_id: str, chunks: list[str], usage: dict, stop_reason: str | None) -> dict:
    return {"model": model_id, "prompt_version": llm.PROMPT_VERSION, "stop_reason": stop_reason,
            "chunks": chunks, "usage": usage}


def read_key_from_env_file(path: Path) -> str | None:
    """ANTHROPIC_API_KEY 한 줄만 읽는다. 값은 반환만 하고 출력하지 않는다."""
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        name, sep, value = line.strip().partition("=")
        if sep and name.strip() == "ANTHROPIC_API_KEY":
            return value.strip().strip('"').strip("'") or None
    return None


def _s(v: float | None) -> str:
    return "-" if v is None else f"{v:.2f}s"


def print_report(results: dict[str, list[RunResult]], live: bool) -> None:
    print(f"\n[{'실제' if live else '가짜(FakeLLM 재생)'}] 후보 {len(FAKE_CANDIDATES)}곳, "
          f"prompt {llm.PROMPT_VERSION}")
    for key, runs in results.items():
        print(f"\n{llm.MODELS[key].model_id}")
        for r in runs:
            tag = " (첫 호출)" if r.run == 1 else ""
            cost = "-" if r.cost_usd is None else f"${r.cost_usd:.4f}"
            tokens = "-" if r.usage is None else f"{r.usage['input_tokens']}/{r.usage['output_tokens']}"
            state = "유효" if r.valid else "무효: " + "; ".join(r.errors)
            print(f"  {r.run}회{tag}: 첫 장소 {_s(r.first_pick_s)}, 전체 {_s(r.total_s)}, "
                  f"토큰(입력/출력) {tokens}, {cost}, {state}")
    print("\n| 모델 | 첫 호출 첫 장소 | 첫 장소 p50 | 첫 장소 최대 | 전체 p50 | 유효율 | 1회 비용 |")
    print("|---|---|---|---|---|---|---|")
    for key, runs in results.items():
        s = summarize(runs)
        cost = "-" if s["cost_per_run_usd"] is None else f"${s['cost_per_run_usd']:.4f}"
        if s["uncosted_runs"]:
            cost += f" (미집계 {s['uncosted_runs']}회)"
        first = _s(s["first_call_first_pick_s"]) + ("" if s["first_call_valid"] else " 무효")
        print(f"| {llm.MODELS[key].model_id} | {first} | "
              f"{_s(s['first_pick_p50_s'])} | {_s(s['first_pick_max_s'])} | {_s(s['total_p50_s'])} | "
              f"{s['valid']} | {cost} |")
    print("(첫 호출 제외. p50·최대·전체는 유효한 회차만, 1회 비용은 전체 회차 평균)")


async def measure(models: list[str], runs: int, live: bool, chunk_delay_s: float, api_key: str | None):
    req = fake_request()
    results: dict[str, list[RunResult]] = {}
    for key in models:
        cfg = llm.MODELS[key]
        if live:
            client = llm.AnthropicLLM(api_key=api_key, max_retries=0)  # 재시도 백오프가 지연에 섞이지 않게
        else:
            recorded = sorted(FIXTURE_DIR.glob(f"{key}-*.json")) or [llm.SAMPLE_FIXTURE]
            client = llm.FakeLLM(recorded, chunk_delay_s=chunk_delay_s)
        results[key] = []
        for n in range(1, runs + 1):
            r = await run_once(client, cfg, n, req)
            results[key].append(r)
            if live and r.usage is not None:
                path = FIXTURE_DIR / f"{key}-{n}.json"
                path.write_text(json.dumps(fixture_record(cfg.model_id, r.chunks, r.usage, r.stop_reason),
                                           ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return results


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--fake", action="store_true", help="녹화 응답 재생(네트워크 없음)")
    mode.add_argument("--live", action="store_true", help="실제 Claude 호출(유료)")
    ap.add_argument("--runs", type=int, default=5, help="모델별 호출 횟수(1회차는 첫 호출로 따로 표시)")
    ap.add_argument("--models", default="opus,sonnet,haiku", help="쉼표로 구분: " + ",".join(llm.MODELS))
    ap.add_argument("--chunk-delay", type=float, default=0.02, help="가짜 모드 조각 간격(초)")
    args = ap.parse_args(argv)
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    unknown = [m for m in models if m not in llm.MODELS]
    if unknown or args.runs < 1:
        ap.error(f"알 수 없는 모델 {unknown} 또는 --runs < 1")

    api_key = None
    if args.live:
        api_key = os.environ.get("ANTHROPIC_API_KEY") or read_key_from_env_file(ENV_FILE)
        if not api_key:
            print("ANTHROPIC_API_KEY가 환경변수와 backend/.env 어디에도 없다. 실제 모드를 멈춘다.")
            return 2
        print(f"실제 호출 {len(models) * args.runs}회를 시작한다(모델 {len(models)}개 × {args.runs}회).")

    results = asyncio.run(measure(models, args.runs, args.live, args.chunk_delay, api_key))
    print_report(results, args.live)
    return 0


if __name__ == "__main__":
    sys.exit(main())
