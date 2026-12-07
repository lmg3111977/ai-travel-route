"""방문 순서·구간·타임라인(4_설계 정본 6·7번, S4).

- 순서: 출발 지점에서 시작, 끝점 자유, 총 이동시간 최소(전수 탐색). [제안] 순서 탐색은 정본 7번 식의 추정
  이동시간으로 한다(모든 장소 쌍을 구글에 물으면 요청당 호출이 수십 번이라 쿼터를 넘는다).
- 구간: 직선 1.2km 이하는 구글 Routes 도보(폴리라인·시간·거리), 실패·시간 초과면 직선×1.3 ÷ 80m/분.
  1.2km 초과는 전철 추정 = 10분 + 직선×1.3 ÷ 500m/분 + "추정"(estimated) + 구글 지도 대중교통 링크.
- 구글 경로 결과는 응답에만 싣고 저장하지 않는다(D-025, rec_log에 넣지 않음).
- 요청당 도보 호출 상한 MAX_WALK_CALLS: 콘솔 일일 쿼터 ComputeRoutes 300 ÷ 서비스 일일 상한 15회 안.
"""
import asyncio
import itertools
import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from app.contract import Leg, TimelineItem
from app.recommend import distance_m
from app.repo import PlaceRow

log = logging.getLogger(__name__)

WALK_MAX_M = 1200
DETOUR = 1.3           # 직선 → 실제 길 [조정]
WALK_M_PER_MIN = 80
TRANSIT_M_PER_MIN = 500
TRANSIT_BASE_MIN = 10
WINDOW_MIN = {"half": 240, "full": 480}
MAX_WALK_CALLS = 7     # 장소 최대 7곳 = 구간 최대 7개
WALK_TIMEOUT_S = 5.0
ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
ROUTES_FIELD_MASK = "routes.duration,routes.distanceMeters,routes.polyline.encodedPolyline"


@dataclass(frozen=True)
class WalkResult:
    minutes: int
    meters: int
    polyline: str


class WalkRouter(Protocol):
    real_calls: bool  # 실제 구글 호출이면 True(rec_log.google_calls에 셈)

    async def walk(self, a: tuple[float, float], b: tuple[float, float]) -> WalkResult: ...


def encode_polyline(points: Sequence[tuple[float, float]]) -> str:
    """구글 Encoded Polyline 알고리즘(정밀도 1e-5). 가짜 Routes 응답용."""
    out, prev = [], (0, 0)
    for lat, lng in points:
        cur = (round(lat * 1e5), round(lng * 1e5))
        for v in (cur[0] - prev[0], cur[1] - prev[1]):
            v = ~(v << 1) if v < 0 else v << 1
            while v >= 0x20:
                out.append(chr((0x20 | (v & 0x1F)) + 63))
                v >>= 5
            out.append(chr(v + 63))
        prev = cur
    return "".join(out)


def decode_polyline(s: str) -> list[tuple[float, float]]:
    pts, idx, lat, lng = [], 0, 0, 0
    while idx < len(s):
        vals = []
        for _ in range(2):
            shift = result = 0
            while True:
                b = ord(s[idx]) - 63
                idx += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            vals.append(~(result >> 1) if result & 1 else result >> 1)
        lat, lng = lat + vals[0], lng + vals[1]
        pts.append((round(lat / 1e5, 5), round(lng / 1e5, 5)))
    return pts


class FakeWalkRouter:
    """가짜 Routes(개발 기본·시험). 직선을 살짝 꺾은 길, 거리 직선×1.25, 걷는 속도 75m/분."""
    real_calls = False

    async def walk(self, a, b) -> WalkResult:
        d = distance_m(a, b)
        bend = (a[0] + (b[0] - a[0]) * 0.5 + (b[1] - a[1]) * 0.1, a[1] + (b[1] - a[1]) * 0.5 - (b[0] - a[0]) * 0.1)
        meters = math.ceil(d * 1.25)
        return WalkResult(minutes=max(1, math.ceil(meters / 75)), meters=meters, polyline=encode_polyline([a, bend, b]))


class GoogleWalkRouter:
    """구글 Routes computeRoutes(WALK), 필드 마스크는 시간·거리·폴리라인만. GOOGLE_MODE=live에서만 쓴다."""
    real_calls = True

    def __init__(self, api_key: str, client=None) -> None:
        import httpx2

        self._key = api_key
        self._client = client or httpx2.AsyncClient(timeout=WALK_TIMEOUT_S)

    async def walk(self, a, b) -> WalkResult:
        def loc(p):
            return {"location": {"latLng": {"latitude": p[0], "longitude": p[1]}}}
        r = await self._client.post(ROUTES_URL, json={"origin": loc(a), "destination": loc(b), "travelMode": "WALK"},
                                    headers={"X-Goog-Api-Key": self._key, "X-Goog-FieldMask": ROUTES_FIELD_MASK})
        if r.status_code >= 400:  # 구글이 본문에 주는 이유(PERMISSION_DENIED 등)를 남긴다(키는 헤더라 안 찍힘)
            log.warning("Routes %s: %s", r.status_code, r.text[:300])
        r.raise_for_status()
        route = r.json()["routes"][0]  # 경로가 없으면 KeyError·IndexError → 직선 대체
        seconds = int(route["duration"].rstrip("s"))
        return WalkResult(minutes=max(1, math.ceil(seconds / 60)), meters=int(route["distanceMeters"]),
                          polyline=route["polyline"]["encodedPolyline"])


@dataclass
class RoutePlan:
    order: list[str]
    legs: list[Leg]
    timeline: list[TimelineItem]
    removed: list[str]
    walk_calls: int = 0
    walk_failures: int = 0


def _maps_url(a: tuple, b: tuple, mode: str) -> str:
    return (f"https://www.google.com/maps/dir/?api=1&origin={a[0]:.6f},{a[1]:.6f}"
            f"&destination={b[0]:.6f},{b[1]:.6f}&travelmode={mode}")


def estimate_minutes(d: float) -> int:
    """정본 7번 식: 1.2km 이하 도보 추정, 초과 전철 추정."""
    if d <= WALK_MAX_M:
        return math.ceil(d * DETOUR / WALK_M_PER_MIN)
    return TRANSIT_BASE_MIN + math.ceil(d * DETOUR / TRANSIT_M_PER_MIN)


def _estimated_leg(frm: str, to: str, a: tuple, b: tuple) -> Leg:
    d = distance_m(a, b)
    walk = d <= WALK_MAX_M
    return Leg(**{"from": frm, "to": to, "mode": "walk" if walk else "transit_est", "minutes": estimate_minutes(d),
                  "meters": round(d * DETOUR), "polyline": None, "estimated": True,
                  "maps_url": _maps_url(a, b, "walking" if walk else "transit")})


def _clock(start: str, minutes: int) -> str:
    total = int(start[:2]) * 60 + int(start[3:]) + minutes
    return f"{total // 60 % 24:02d}:{total % 60:02d}"


def _best_order(pts: dict[str, tuple]) -> tuple[int, list[str]]:
    """숫자 표로 전수 탐색(최대 7곳 = 5040가지)."""
    keys = ["start", *[k for k in pts if k != "start"]]
    m = {(a, b): estimate_minutes(distance_m(pts[a], pts[b])) for a in keys for b in keys if a != b}
    best: tuple[int, list[str]] | None = None
    for perm in itertools.permutations(keys[1:]):
        travel = m[("start", perm[0])] + sum(m[(perm[i], perm[i + 1])] for i in range(len(perm) - 1))
        if best is None or travel < best[0]:
            best = (travel, list(perm))
    return best


def fits(start: dict, stops: Sequence[tuple[PlaceRow, int]], duration: str) -> bool:
    """R2b: 이 장소들이 빼는 곳 없이 시간창에 들어가는지(plan의 빼기 판단과 같은 추정 이동시간)."""
    pts = {"start": (start["lat"], start["lng"])} | {r.id: (r.lat, r.lng) for r, _ in stops}
    travel, _ = _best_order(pts)
    return travel + sum(s for _, s in stops) <= WINDOW_MIN[duration]


async def plan(start: dict, stops: Sequence[tuple[PlaceRow, int]], start_time: str, duration: str,
               walker: WalkRouter, *, walk_timeout_s: float = WALK_TIMEOUT_S,
               max_walk_calls: int = MAX_WALK_CALLS, on_walk_calls=None) -> RoutePlan:
    """순서는 추정 이동시간으로 전수 탐색하고, 시간창을 넘치면 체류가 짧은 장소부터 뺀다(마지막 한 곳은 남김).
    정한 순서의 1.2km 이하 구간만 구글 도보로 바꾼다(병렬, 앞 구간부터 상한까지). 타임라인은 바뀐 시간으로 계산한다."""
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

    seq = ["start", *order]
    legs = [_estimated_leg(a, b, pts[a], pts[b]) for a, b in zip(seq, seq[1:])]
    walk_idx = [i for i, leg in enumerate(legs) if leg.mode == "walk"][:max_walk_calls]

    async def one(i: int) -> WalkResult | None:
        try:
            async with asyncio.timeout(walk_timeout_s):
                return await walker.walk(pts[seq[i]], pts[seq[i + 1]])
        except Exception:
            log.warning("구글 도보 경로 실패 — 직선 추정으로 대체", exc_info=True)
            return None

    if on_walk_calls:
        on_walk_calls(len(walk_idx))  # 구글 도보 호출이 나가기 전에 수를 알린다(끊겨도 정산이 맞게)
    results = await asyncio.gather(*(one(i) for i in walk_idx))
    if walk_idx and all(r is None for r in results):
        log.error("구글 도보 경로가 모두 실패(Routes 키·API 사용 설정·쿼터 확인) — 직선 추정으로 진행")
    failures = 0
    for i, res in zip(walk_idx, results):
        if res is None:
            failures += 1
            continue
        legs[i] = legs[i].model_copy(update={"minutes": res.minutes, "meters": res.meters,
                                             "polyline": res.polyline, "estimated": False})

    timeline, t = [], 0
    for leg in legs:
        t += leg.minutes
        timeline.append(TimelineItem(id=leg.to, arrive=_clock(start_time, t), depart=_clock(start_time, t + stay[leg.to])))
        t += stay[leg.to]
    return RoutePlan(order=order, legs=legs, timeline=timeline, removed=removed,
                     walk_calls=len(walk_idx), walk_failures=failures)
