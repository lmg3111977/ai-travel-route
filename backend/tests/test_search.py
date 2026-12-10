"""P1 묶음·순서 정확 탐색(app/search.py): 손 계산 정답 · 전수 탐색과 같은 답 · 시간."""
import itertools
import math
import random
import time

import pytest

from app import search


def brute(ids, scores, minutes, lo, hi, alpha, lam):
    """정답 확인용: 모든 묶음·모든 순서."""
    best = None
    for k in range(lo, hi + 1):
        for combo in itertools.combinations(ids, k):
            for perm in itertools.permutations(combo):
                v = search.objective(perm, scores, minutes, alpha, lam)
                if best is None or v > best[0] + 1e-9:
                    best = (v, list(perm))
    return best


def test_objective_counts_each_theme_once():
    scores = {"a": {"야경": 9, "디저트": 0}, "b": {"야경": 8, "디저트": 1}, "c": {"야경": 0, "디저트": 7}}
    m = {("start", "a"): 10, ("a", "b"): 10, ("a", "c"): 10, ("b", "c"): 10, ("start", "c"): 10, ("c", "a"): 10}
    # 야경 최고 9(a) + 디저트 최고 7(c) + α·(9 + 7) − λ·20
    assert search.objective(["a", "c"], scores, m, alpha=0.5, lam=0.1) == pytest.approx(16 + 8 - 2)


def test_picks_close_set_over_slightly_better_far_place():
    # 야경 a(9, 먼 곳)·b(8, 가까운 곳), 디저트 c(8, 가까움). 2곳이면 b·c가 이동이 적어 이긴다
    scores = {"a": {"야경": 9, "디저트": 0}, "b": {"야경": 8, "디저트": 0}, "c": {"야경": 0, "디저트": 8}}
    m = {}
    far = {"a"}
    for x, y in itertools.permutations(["start", "a", "b", "c"], 2):
        m[(x, y)] = 60 if far & {x, y} else 5
    value, order = search.best_route(["a", "b", "c"], scores, m, k_range=(2, 2), alpha=0.5, lam=0.1)
    assert sorted(order) == ["b", "c"]
    assert order[0] in {"b", "c"} and value == pytest.approx(16 + 8 - 1)


@pytest.mark.parametrize("seed", range(6))
def test_matches_brute_force_on_small_random_cases(seed):
    rng = random.Random(seed)
    ids = [f"p{i}" for i in range(8)]
    themes = ["야경", "디저트", "사진"]
    scores = {i: {t: rng.randint(0, 10) for t in themes} for i in ids}
    pts = {"start": (0, 0)} | {i: (rng.random(), rng.random()) for i in ids}
    m = {(a, b): round(60 * ((pts[a][0] - pts[b][0]) ** 2 + (pts[a][1] - pts[b][1]) ** 2) ** 0.5) + 3
         for a in pts for b in pts if a != b}
    lo, hi = (3, 4) if seed % 2 else (5, 6)
    got = search.best_route(ids, scores, m, k_range=(lo, hi), alpha=0.5, lam=0.1, top_n=8)
    want = brute(ids, scores, m, lo, hi, 0.5, 0.1)
    assert got[0] == pytest.approx(want[0])


def test_fewer_candidates_than_minimum_takes_all():
    scores = {"a": {"x": 5}, "b": {"x": 4}}
    m = {(x, y): 5 for x, y in itertools.permutations(["start", "a", "b"], 2)}
    _, order = search.best_route(["a", "b"], scores, m, k_range=(3, 4), alpha=0.5, lam=0.1)
    assert sorted(order) == ["a", "b"]


def test_shortlist_keeps_best_place_of_each_theme():
    # 사진 점수는 한 곳만 높고 나머지 테마 합은 낮아도, 축소 목록에 들어가야 한다
    scores = {f"p{i}": {"야경": 9, "사진": 0} for i in range(15)} | {"photo": {"야경": 0, "사진": 10}}
    short = search.shortlist(list(scores), scores, top_n=12, alpha=0.5)
    assert "photo" in short and len(short) == 12


def test_twenty_candidates_full_day_under_one_second():
    rng = random.Random(1)
    ids = [f"p{i}" for i in range(20)]
    scores = {i: {t: rng.randint(0, 10) for t in ("a", "b", "c")} for i in ids}
    m = {(a, b): rng.randint(3, 40) for a in ["start", *ids] for b in ["start", *ids] if a != b}
    times = []
    for _ in range(5):
        t0 = time.perf_counter()
        search.best_route(ids, scores, m, k_range=(5, 7), alpha=0.5, lam=0.1)
        times.append(time.perf_counter() - t0)
    assert max(times) < 1.0, times


def test_leg_over_cap_is_never_used():
    """P2: 상한을 넘는 구간(무한대)은 잇지 않고, 상한 안 루트가 없으면 값이 -무한대."""
    inf = math.inf
    scores = {i: {"t": 5.0} for i in "abc"}
    m = {("start", "a"): 1, ("start", "b"): 1, ("start", "c"): inf, ("a", "b"): inf, ("b", "a"): inf,
         ("a", "c"): 1, ("c", "a"): 1, ("b", "c"): 1, ("c", "b"): 1}
    value, order = search.best_route(list("abc"), scores, m, k_range=(3, 3), alpha=0.5, lam=0.1)
    assert search.feasible(value) and order in (["a", "c", "b"], ["b", "c", "a"])
    for k in [("a", "c"), ("c", "a"), ("b", "c"), ("c", "b")]:
        m[k] = inf
    value, order = search.best_route(list("abc"), scores, m, k_range=(3, 3), alpha=0.5, lam=0.1)
    assert not search.feasible(value) and order == []
    value, order = search.best_route(list("abc"), scores, m, k_range=(1, 3), alpha=0.5, lam=0.1)
    assert search.feasible(value) and len(order) == 1


@pytest.mark.parametrize("seed", range(5))
def test_capped_search_matches_brute_force(seed):
    rnd = random.Random(seed)
    ids = [f"p{i}" for i in range(7)]
    scores = {i: {rnd.choice(["x", "y"]): rnd.randint(0, 10)} for i in ids}
    m = {(a, b): (math.inf if rnd.random() < 0.3 else rnd.randint(1, 20))
         for a in ["start", *ids] for b in ids if a != b}
    value, order = search.best_route(ids, scores, m, k_range=(3, 4), alpha=0.5, lam=0.1, top_n=7)
    want = brute(ids, scores, m, 3, 4, 0.5, 0.1)
    if math.isfinite(want[0]):
        assert value == pytest.approx(want[0])
        assert search.objective(order, scores, m, 0.5, 0.1) == pytest.approx(want[0])
    else:
        assert not search.feasible(value)


@pytest.mark.parametrize("seed", range(6))
def test_must_ids_are_always_in_the_set_and_match_brute_force(seed):
    """P4: must_ids(점수가 낮고 멀어도)를 모두 포함한 묶음 중 최선 — 전수 탐색(그 묶음만)과 같은 값."""
    rng = random.Random(seed)
    ids = [f"p{i}" for i in range(9)]
    scores = {i: {"야경": rng.randint(0, 10), "디저트": rng.randint(0, 10)} for i in ids}
    must = ["p7", "p8"]
    for i in must:
        scores[i] = {"야경": 0, "디저트": 0}
    pts = {"start": (0, 0)} | {i: (rng.random(), rng.random()) for i in ids} | {"p8": (3.0, 3.0)}
    m = {(a, b): round(60 * ((pts[a][0] - pts[b][0]) ** 2 + (pts[a][1] - pts[b][1]) ** 2) ** 0.5) + 3
         for a in pts for b in pts if a != b}
    value, order = search.best_route(ids, scores, m, k_range=(3, 4), alpha=0.5, lam=0.1, top_n=9, must_ids=must)
    assert set(must) <= set(order) and 3 <= len(order) <= 4
    _, cut = search.best_route(ids, scores, m, k_range=(3, 4), alpha=0.5, lam=0.1, top_n=3, must_ids=must)
    assert set(must) <= set(cut)  # 상위 몇 곳만 남겨도 꼭 갈 곳은 남는다
    want = max((search.objective(perm, scores, m, 0.5, 0.1), perm)
               for k in (3, 4) for combo in itertools.combinations(ids, k) if set(must) <= set(combo)
               for perm in itertools.permutations(combo))
    assert value == pytest.approx(want[0])


# --- 같은 테마 연속 벌점(same_theme_penalty) ---

def brute_pen(ids, scores, minutes, lo, hi, alpha, lam, pen):
    best = None
    for k in range(lo, hi + 1):
        for combo in itertools.combinations(ids, k):
            for perm in itertools.permutations(combo):
                v = search.objective(perm, scores, minutes, alpha, lam, same_theme_penalty=pen)
                if best is None or v > best[0] + 1e-9:
                    best = (v, list(perm))
    return best


@pytest.mark.parametrize("seed", range(12))
def test_same_theme_penalty_matches_brute_force(seed):
    rng = random.Random(seed)
    ids = [f"p{i}" for i in range(7)]
    themes = ["sight", "food", "cafe"]
    # 단일 루트처럼 장소마다 테마 하나(점수), 일부는 여러 테마(주 테마 = 가장 높은 점수)
    scores = {i: ({rng.choice(themes): rng.randint(0, 10)} if n % 3 else
                  {t: rng.randint(0, 10) for t in themes}) for n, i in enumerate(ids)}
    pts = {"start": (0, 0)} | {i: (rng.random(), rng.random()) for i in ids}
    m = {(a, b): round(60 * ((pts[a][0] - pts[b][0]) ** 2 + (pts[a][1] - pts[b][1]) ** 2) ** 0.5) + 3
         for a in pts for b in pts if a != b}
    lo, hi = (3, 4) if seed % 2 else (4, 5)
    pen = (0.4, 1.5, 3.0)[seed % 3]
    got = search.best_route(ids, scores, m, k_range=(lo, hi), alpha=0.5, lam=0.2, top_n=7, same_theme_penalty=pen)
    want = brute_pen(ids, scores, m, lo, hi, 0.5, 0.2, pen)
    assert got[0] == pytest.approx(want[0])
    assert search.objective(got[1], scores, m, 0.5, 0.2, same_theme_penalty=pen) == pytest.approx(got[0])


def test_zero_penalty_keeps_previous_result_exactly():
    rng = random.Random(3)
    ids = [f"p{i}" for i in range(8)]
    scores = {i: {rng.choice(["sight", "food"]): rng.randint(0, 10)} for i in ids}
    m = {(a, b): rng.randint(3, 30) for a in ["start", *ids] for b in ids if a != b}
    assert search.best_route(ids, scores, m, k_range=(5, 7)) == \
        search.best_route(ids, scores, m, k_range=(5, 7), same_theme_penalty=0.0)


def test_penalty_splits_same_theme_run_on_a_line():
    """출발 → a(카페) → b(카페) → c(맛집)이 한 줄이면 벌점 없이는 a·b가 붙고, 벌점이 크면 카페 사이에 맛집을 둔다."""
    x = {"start": 0, "a": 1, "b": 2, "c": 3}
    m = {(p, q): 5 * abs(x[p] - x[q]) for p in x for q in x if p != q}
    scores = {"a": {"cafe": 8}, "b": {"cafe": 8}, "c": {"food": 8}}
    _, plain = search.best_route(list("abc"), scores, m, k_range=(3, 3), lam=0.1)
    _, spread = search.best_route(list("abc"), scores, m, k_range=(3, 3), lam=0.1, same_theme_penalty=2.0)
    assert plain == ["a", "b", "c"] and search.same_theme_pairs(plain, scores) == 1
    assert search.same_theme_pairs(spread, scores) == 0
