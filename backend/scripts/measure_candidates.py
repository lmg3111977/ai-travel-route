"""R1 후보 단계 측정(Claude 호출 없음): 후보 20곳 고르기를 R1 전(seed 무작위)과 MMR(λ별)로 비교한다.

  가짜(기본, 네트워크 없음): python -X utf8 scripts/measure_candidates.py
      → fixture 36곳 + 가짜 해시 임베딩. 흐름 확인용(수치는 대표성 없음)
  실제(민규 승인 후):        python -X utf8 scripts/measure_candidates.py --db --live-embed
      → DB 장소·벡터 읽기만 + 메모 임베딩 Voyage 호출(메모 사례 수만큼, 약 6회·토큰 수백)

지표(사례 × 방법, seed 1..N 평균):
- 관련 수: 후보 20곳 안의 '메모 관련 장소' 수. 관련 = --labels JSON({사례 이름: [장소 id]})이 있으면 그것,
  없으면 대리 지표로 그 사례 풀에서 메모 유사도 상위 --top-k곳(같은 임베딩으로 재므로 MMR에 유리한 잣대 — 참고용).
- 몫 위반: 덜 알려진 곳 수가 R1 전 후보와 다르거나 테마 칸 최소(칸 크기, 있는 수 중 작은 쪽)를 못 채운 횟수. 0이어야 한다.
- Jaccard: 같은 조건 seed 1..N 후보 집합의 이웃 쌍 평균(낮을수록 [다시 추천] 때 덜 겹침).
- 후보 안 유사도: 후보 20곳끼리 평균 코사인(낮을수록 비슷한 곳이 덜 겹침, MMR이 줄이려는 값).
메모 없는 사례도 몫 위반·Jaccard를 잰다(D-058 ①: 메모 없을 때 MMR 다양성의 효과 확인).
"""
import argparse
import asyncio
import json
import random
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from eval_quality import (  # noqa: E402
    ConfigError, ReadOnlyDbRepository, env_value, jaccard, load_cases, load_places, make_request,
)

from app import embed, recommend  # noqa: E402
from app.repo import FIXTURE_PATH, FixtureRepository  # noqa: E402

LAMBDAS = (0.5, 0.7)
NO_NOTE_CASES = ("base_r1", "food_cafe_r1")  # 메모 없는 사례 몇 개(다양성만 비교)


def quota_violation(cands, ref, pool, req) -> bool:
    if sum(c.lesser_known for c in cands) != sum(c.lesser_known for c in ref):
        return True
    have = Counter((c.theme, c.lesser_known) for c in cands)
    avail = Counter((p.theme, p.lesser_known) for p in pool)
    quota = recommend.LESSER_KNOWN_QUOTA[req.lesser_known]
    for is_lk, sizes in recommend.slot_sizes(quota, len(req.themes)):
        for theme, n in zip(req.themes, sizes):
            if have[(theme, is_lk)] < min(n, avail[(theme, is_lk)]):
                return True
    return False


def candidates(method, pool, req, seed, index, note_vec):
    if method == "random":
        return recommend.select_candidates(pool, req, random.Random(seed))
    rng = random.Random(seed)
    by_id = {p.id: p for p in pool}
    ranked = embed.mmr_order(list(by_id), index, note_vec, lam=method, noise=embed.EmbedSettings.mmr_noise, rng=rng)
    return recommend.select_candidates([by_id[i] for i in ranked], req, rng, preordered=True)


def measure(cases, places, city, index, note_vecs, *, seeds, labels, top_k) -> list[dict]:
    rows = []
    for case in cases:
        req = make_request(case)
        pool = recommend.filter_places(list(places.values()), req, city.start_points[case.get("start_point", "namba")])  # 사례의 출발 지점(P4 전 방식)
        note_vec = note_vecs.get(case["name"])
        if case["name"] in labels:
            related, basis = set(labels[case["name"]]), "labels"
        elif note_vec:
            near = sorted((p.id for p in pool if p.id in index), key=lambda i: -embed.dot(note_vec, index.vecs[i]))
            related, basis = set(near[:top_k]), f"top{top_k}"
        else:
            related, basis = set(), "-"
        for method in ("random", *LAMBDAS):
            sets, rel, bad, intra = [], [], 0, []
            for s in range(1, seeds + 1):
                got = candidates(method, pool, req, s, index, note_vec)
                ref = candidates("random", pool, req, s, index, note_vec)
                bad += quota_violation(got, ref, pool, req)
                ids = {c.id for c in got}
                sets.append(ids)
                vec_ids = [i for i in ids if i in index]
                if len(vec_ids) >= 2:  # 적재 중이라 벡터 있는 후보가 적으면 건너뜀
                    intra.append(statistics.mean(index.sim(a, b) for k, a in enumerate(vec_ids)
                                                 for b in vec_ids[k + 1:]))
                rel.append(len(ids & related))
            rows.append({"case": case["name"], "note": bool(case.get("note")), "method": str(method),
                         "related": statistics.mean(rel) if related else None, "related_basis": basis,
                         "quota_violations": bad, "intra_sim": statistics.mean(intra) if intra else None,
                         "jaccard": statistics.mean(jaccard(a, b) for a, b in zip(sets, sets[1:]))})
    return rows


def print_rows(rows) -> None:
    print(f"{'사례':<20} {'방법':<7} {'관련 수':>8} {'기준':<7} {'몫 위반':>6} {'Jaccard':>8} {'후보안유사':>9}")
    for r in rows:
        rel = "-" if r["related"] is None else f"{r['related']:.1f}"
        print(f"{r['case']:<20} {r['method']:<7} {rel:>8} {r['related_basis']:<7} {r['quota_violations']:>6} "
              f"{r['jaccard']:>8.2f} {'-' if r['intra_sim'] is None else format(r['intra_sim'], '.3f'):>9}")
    total = sum(r["quota_violations"] for r in rows)
    print(f"[candidates] 몫 위반 합계 {total}건" + (" — 통과" if total == 0 else " — 실패"))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--db", action="store_true", help="DB 장소·벡터 읽기만(--live-embed와 함께)")
    p.add_argument("--live-embed", action="store_true", help="메모를 Voyage로 임베딩(유료 아님·무료 구간, 승인 후)")
    p.add_argument("--seeds", type=int, default=10)
    p.add_argument("--top-k", type=int, default=10)
    p.add_argument("--labels", help="관련 장소 정답 JSON {사례 이름: [장소 id]}")
    p.add_argument("--json", help="결과 JSON 경로(선택)")
    args = p.parse_args(argv)
    if args.db != args.live_embed:
        p.error("--db와 --live-embed는 함께 쓴다(DB 벡터는 Voyage 공간이라 가짜 메모 벡터와 비교할 수 없다)")

    try:
        repo = ReadOnlyDbRepository(env_value("DATABASE_URL")) if args.db else FixtureRepository(FIXTURE_PATH)
        city, places = load_places(repo)
    except ConfigError as e:
        print(f"[candidates] 설정 문제: {e}")
        return 2
    embedder = embed.VoyageEmbedder(env_value("VOYAGE_API_KEY")) if args.live_embed else embed.FakeEmbedder()
    index = embed.VectorIndex.build(repo.place_vectors("osaka", embedder.model))
    if not len(index):
        print(f"[candidates] {embedder.model} 장소 벡터가 없습니다(embed_texts.py 적재 전)")
        return 2
    cases = [c for c in load_cases() if c.get("note") or c["name"] in NO_NOTE_CASES]

    async def embed_notes():
        out = {}
        for c in cases:
            if c.get("note"):
                vec, status, _, _ = await embed.embed_note(embedder, make_request(c).note, 10)
                if vec is None:
                    raise RuntimeError(f"메모 임베딩 실패 {status}")
                out[c["name"]] = vec
        return out

    note_vecs = asyncio.run(embed_notes())
    labels = json.loads(Path(args.labels).read_text(encoding="utf-8")) if args.labels else {}
    print(f"[candidates] 장소 {len(places)}곳(벡터 {len(index)}곳) · 사례 {len(cases)}개 · seed {args.seeds}개 · "
          f"{'실제' if args.live_embed else '가짜'} 임베딩")
    rows = measure(cases, places, city, index, note_vecs, seeds=args.seeds, labels=labels, top_k=args.top_k)
    print_rows(rows)
    if args.json:
        Path(args.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0 if all(r["quota_violations"] == 0 for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
