"""P1 장소 묶음과 방문 순서를 함께 고르는 정확 탐색(D-070·D-071, 5_구현계획 P1).

목적식(클수록 좋음) = Σ_테마 max_{i∈묶음} 점수[i][테마] + α·Σ_{i∈묶음} 적합도[i] − λ·이동 분(출발점 → 순서대로, 끝 자유)
- 적합도[i] = 그 장소의 테마 점수 중 최고값. 첫 항은 테마마다 가장 잘 맞는 한 곳만 세어, 한 테마가 묶음을 다 차지하지 않게 한다.
- 방법: 점수로 후보를 top_n곳으로 줄인 뒤(테마마다 최고 점수 곳은 반드시 남김), 출발점 고정·끝 자유의 부분집합 DP(Held-Karp)로
  묶음마다 최단 순서를 구하고 목적식이 가장 큰 묶음·순서를 고른다. 축소 목록 안에서는 정확하다.
- 같은 값이면 먼저 나온 묶음(축소 목록 순서 기준)을 고른다 → 같은 입력이면 같은 답.
- P2 한 번 이동 상한: 이동 분표에서 상한을 넘는 구간은 무한대(routing.cost_table) → 그 구간을 잇지 않는다.
  상한 안 루트가 하나도 없으면 값이 -무한대(feasible로 확인).
- P4 꼭 갈 곳(must_ids, D-065): 점수와 상관없이 축소 목록 맨 앞에 넣고, 고르는 묶음은 꼭 갈 곳을 모두 포함해야 한다.
- 같은 테마 연속(same_theme_penalty, 기본 0 = 없음): 바로 이어 방문하는 두 곳의 주 테마(점수가 가장 높은 테마)가 같으면
  한 번에 이만큼 뺀다(카페→카페 몰림 완화). 구간마다 더해지는 값이라 DP가 그대로 정확하다(λ > 0일 때).
"""
import math
from collections.abc import Collection, Sequence

# P1d(2026-12-09, 실제 Haiku 40사례 점수로 격자 재탐색): 0.5·0.1은 모든 사례가 최대 장소 수(총 이동 66.6분).
# 0.3·0.2 → 하루 5·6·7곳이 13·8·5사례로 갈리고 총 이동 42.6분·테마 충족 0.99(점수 7인 곳 ≈ 이동 10분 값)
ALPHA = 0.3   # [조정] 적합도 비중
LAMBDA = 0.2  # [조정] 이동 1분 = 0.2점
DEFAULT_SCORE = 5.0  # 점수가 없는 곳(옛 rec의 바꾸기)
TOP_N = 14    # [조정] 축소 목록 크기. 로컬 측정(후보 20·하루 5~7곳, 2026-12-09): 12곳 p95 67ms · 14곳 168ms · 16곳 581ms → 14

Minutes = dict[tuple[str, str], float]
Scores = dict[str, dict[str, float]]


def fit(s: dict[str, float]) -> float:
    return max(s.values(), default=0.0)


def main_theme(s: dict[str, float]) -> str | None:
    """점수가 가장 높은 테마(같으면 이름 순 앞), 점수가 없으면 None."""
    return min(s, key=lambda t: (-s[t], t)) if s else None


def same_theme_pairs(order: Sequence[str], scores: Scores) -> int:
    th = [main_theme(scores[i]) for i in order]
    return sum(1 for a, b in zip(th, th[1:]) if a is not None and a == b)


def objective(order: Sequence[str], scores: Scores, minutes: Minutes, alpha: float = ALPHA,
              lam: float = LAMBDA, same_theme_penalty: float = 0.0) -> float:
    themes = {t for i in order for t in scores[i]}
    cover = sum(max(scores[i].get(t, 0.0) for i in order) for t in themes)
    seq = ["start", *order]
    travel = sum(minutes[(a, b)] for a, b in zip(seq, seq[1:]))
    penalty = same_theme_penalty * same_theme_pairs(order, scores) if same_theme_penalty else 0.0
    return cover + alpha * sum(fit(scores[i]) for i in order) - lam * travel - penalty


def shortlist(ids: Sequence[str], scores: Scores, top_n: int = TOP_N, alpha: float = ALPHA,
              must_ids: Collection[str] = ()) -> list[str]:
    """꼭 갈 곳(must_ids, 점수 무관)과 테마마다 최고 점수 곳을 먼저 넣고, 나머지는 (최고 점수 + α·적합도) 순으로 채운다.
    원래 순서가 같은 값의 순위를 정한다."""
    rank = {i: n for n, i in enumerate(ids)}
    themes = sorted({t for i in ids for t in scores[i]})
    keep: list[str] = [i for i in ids if i in must_ids]
    for t in themes:
        best = max(ids, key=lambda i: (scores[i].get(t, 0.0), -rank[i]))
        if best not in keep:
            keep.append(best)
    rest = sorted((i for i in ids if i not in keep), key=lambda i: (-(1 + alpha) * fit(scores[i]), rank[i]))
    return (keep + rest)[:max(top_n, len(must_ids))]


def feasible(value: float) -> bool:
    return math.isfinite(value)


def best_route(ids: Sequence[str], scores: Scores, minutes: Minutes, *, k_range: tuple[int, int],
               alpha: float = ALPHA, lam: float = LAMBDA, top_n: int = TOP_N,
               must_ids: Collection[str] = (), same_theme_penalty: float = 0.0) -> tuple[float, list[str]]:
    """(목적식 값, 방문 순서). 후보가 최소 개수보다 적으면 있는 곳을 모두 쓴다. 상한 안 루트가 없으면 (-무한대, []).
    must_ids(P4): 고르는 묶음이 그 장소를 모두 포함해야 한다(ids에 없는 id는 무시).
    same_theme_penalty: 같은 주 테마 연속 한 번의 벌점(목적식 단위). DP는 이동 분 + 벌점/λ(분 환산)를 최소로 한다."""
    nodes = shortlist(ids, scores, top_n, alpha, must_ids)
    n = len(nodes)
    must_mask = sum(1 << j for j, i in enumerate(nodes) if i in must_ids)
    lo, hi = min(k_range[0], n), min(max(k_range[1], must_mask.bit_count()), n)
    themes = sorted({t for i in nodes for t in scores[i]})
    sv = [[scores[i].get(t, 0.0) for t in themes] for i in nodes]
    fits = [fit(scores[i]) for i in nodes]
    d0 = [minutes[("start", i)] for i in nodes]
    d = [[minutes[(a, b)] if a != b else 0.0 for b in nodes] for a in nodes]
    if same_theme_penalty:  # 같은 주 테마 연속 구간에 벌점을 분으로 환산해 더한다(0이면 d를 그대로 써 결과가 예전과 같다)
        w = same_theme_penalty / lam
        th = [main_theme(scores[i]) for i in nodes]
        d = [[x + w if j != k and th[j] is not None and th[j] == th[k] else x for k, x in enumerate(row)]
             for j, row in enumerate(d)]

    # dp[mask] = {끝 j: (이동 분, 직전 끝)} — 묶음 크기 hi까지만
    dp: dict[int, dict[int, tuple[float, int]]] = {1 << j: {j: (d0[j], -1)} for j in range(n) if d0[j] < math.inf}
    cover: dict[int, list[float]] = {1 << j: sv[j] for j in range(n)}
    fsum: dict[int, float] = {1 << j: fits[j] for j in range(n)}
    layer = sorted(dp)
    best: tuple[float, int, int] | None = None  # (값, mask, 끝)
    for size in range(1, hi + 1):
        if size >= lo:
            for mask in layer:
                if mask & must_mask != must_mask:
                    continue
                end, (travel, _) = min(dp[mask].items(), key=lambda kv: (kv[1][0], kv[0]))
                v = sum(cover[mask]) + alpha * fsum[mask] - lam * travel
                if best is None or v > best[0] + 1e-9:
                    best = (v, mask, end)
        if size == hi:
            break
        nxt: dict[int, dict[int, tuple[float, int]]] = {}
        for mask in layer:
            for j, (t, _) in dp[mask].items():
                for k in range(n):
                    if mask >> k & 1:
                        continue
                    m2 = mask | 1 << k
                    cand = t + d[j][k]
                    if cand == math.inf:  # 상한을 넘는 구간(P2)
                        continue
                    row = nxt.setdefault(m2, {})
                    if k not in row or cand < row[k][0]:
                        row[k] = (cand, j)
                    if m2 not in cover:
                        cover[m2] = [max(a, b) for a, b in zip(cover[mask], sv[k])]
                        fsum[m2] = fsum[mask] + fits[k]
        dp.update(nxt)
        layer = sorted(nxt)
    if best is None:
        return -math.inf, []
    _, mask, end = best
    order = []
    while end != -1:
        order.append(nodes[end])
        _, prev = dp[mask][end]
        mask &= ~(1 << end)
        end = prev
    return best[0], order[::-1]
