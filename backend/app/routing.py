"""방문 순서·구간·타임라인(4_설계 정본 6·7번). S3는 구글 없이 직선 추정만 한다.

S4에서 1.2km 이하 구간을 구글 Routes 도보로 바꾸고 계수를 실제 10구간과 비교해 [조정]한다.
"""
import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass

from app.contract import Leg, TimelineItem
from app.recommend import distance_m
from app.repo import PlaceRow

WALK_MAX_M = 1200
DETOUR = 1.3           # 직선 → 실제 길 [조정]
WALK_M_PER_MIN = 80
TRANSIT_M_PER_MIN = 500
TRANSIT_BASE_MIN = 10
WINDOW_MIN = {"half": 240, "full": 480}


@dataclass
class RoutePlan:
    order: list[str]
    legs: list[Leg]
    timeline: list[TimelineItem]
    removed: list[str]


def _maps_url(a: tuple, b: tuple, mode: str) -> str:
    return (f"https://www.google.com/maps/dir/?api=1&origin={a[0]:.6f},{a[1]:.6f}"
            f"&destination={b[0]:.6f},{b[1]:.6f}&travelmode={mode}")


def _minutes(d: float) -> int:
    if d <= WALK_MAX_M:
        return math.ceil(d * DETOUR / WALK_M_PER_MIN)
    return TRANSIT_BASE_MIN + math.ceil(d * DETOUR / TRANSIT_M_PER_MIN)


def _leg(frm: str, to: str, a: tuple, b: tuple) -> Leg:
    d = distance_m(a, b)
    walk = d <= WALK_MAX_M
    # S3는 도보도 구글 없이 추정이라 estimated=True
    return Leg(**{"from": frm, "to": to, "mode": "walk" if walk else "transit_est", "minutes": _minutes(d),
                  "meters": round(d * DETOUR), "polyline": None, "estimated": True,
                  "maps_url": _maps_url(a, b, "walking" if walk else "transit")})


def _clock(start: str, minutes: int) -> str:
    total = int(start[:2]) * 60 + int(start[3:]) + minutes
    return f"{total // 60 % 24:02d}:{total % 60:02d}"


def _best_order(pts: dict[str, tuple]) -> tuple[int, list[str]]:
    """숫자 표로 전수 탐색(이벤트 루프를 오래 막지 않게 Leg 객체는 최종 순서만 만든다)."""
    keys = ["start", *[k for k in pts if k != "start"]]
    m = {(a, b): _minutes(distance_m(pts[a], pts[b])) for a in keys for b in keys if a != b}
    best: tuple[int, list[str]] | None = None
    for perm in itertools.permutations(keys[1:]):
        travel = m[("start", perm[0])] + sum(m[(perm[i], perm[i + 1])] for i in range(len(perm) - 1))
        if best is None or travel < best[0]:
            best = (travel, list(perm))
    return best


def plan(start: dict, stops: Sequence[tuple[PlaceRow, int]], start_time: str, duration: str) -> RoutePlan:
    """출발 지점에서 시작, 끝점 자유, 총 이동시간 최소(전수 탐색, 최대 7곳 = 5040가지).
    시간창을 넘치면 체류가 짧은 장소부터 뺀다(마지막 한 곳은 남김)."""
    pts = {"start": (start["lat"], start["lng"])}
    pts |= {r.id: (r.lat, r.lng) for r, _ in stops}
    stay = {r.id: s for r, s in stops}
    removed: list[str] = []
    while True:
        travel, order = _best_order(pts)
        if travel + sum(stay[i] for i in order) <= WINDOW_MIN[duration] or len(order) == 1:
            break
        shortest = min(order, key=lambda i: (stay[i], list(stay).index(i)))  # 같으면 먼저 고른 곳
        removed.append(shortest)
        del pts[shortest]
    legs, timeline, t, prev = [], [], 0, "start"
    for pid in order:
        leg = _leg(prev, pid, pts[prev], pts[pid])
        legs.append(leg)
        t += leg.minutes
        timeline.append(TimelineItem(id=pid, arrive=_clock(start_time, t), depart=_clock(start_time, t + stay[pid])))
        t += stay[pid]
        prev = pid
    return RoutePlan(order=order, legs=legs, timeline=timeline, removed=removed)
