"""방문 순서·구간(4_설계 정본 6·7번, S4).

- 순서: P1부터 app/search.py가 묶음과 함께 정한다(출발 지점에서 시작, 끝점 자유). 탐색은 정본 7번 식의 추정
  이동시간표(minutes_table)로 한다(모든 장소 쌍을 구글에 물으면 요청당 호출이 수십 번이라 쿼터를 넘는다).
  시간창으로 장소를 빼지 않는다(D-071 ⑩). 시각·체류는 없다(P1c).
- 구간(수단은 아래 P3): 도보는 구글 Routes 도보(폴리라인·시간·거리), 실패·시간 초과면 직선×1.3 ÷ 80m/분.
  전철 추정(R5) = 장소→역 도보 + 타는 시간(개찰·대기) + 역간 전철 + 환승 가산 + 역→장소 도보,
  양 끝 가까운 역 후보 쌍 중 가장 짧은 값. 1km 안에 역이 없거나 서로 다른 역 쌍이 없거나 역 데이터가 없으면
  옛 식 10분 + 직선×1.3 ÷ 500m/분. 어느 쪽이든 "추정"(estimated) + 구글 지도 대중교통 링크.
  (구글 Routes TRANSIT은 일본에서 경로를 주지 않아(2026-12-07 시험 1회, 빈 응답) 추정으로 둔다.)
- 수단(P3): 구간마다 비용 = min(도보 분 × 걷기 가중치, 전철 추정 분). 환승 벌점은 R5 환승 가산(6·3분)이 맡는다.
  두 비용 차이가 TIE_MIN 안이면 환승 적은 쪽(도보 0), 같으면 전철이 도보보다 느리지 않을 때만 전철(민규 2026-12-09). 비용은 고른 수단의 비용이고, 탐색
  (minutes_table)과 구간(plan)이 같은 선택을 쓴다. 전철 추정은 역 경유(R5)가 되면 거리와 상관없이 비교하고, 안 되면
  1.2km 초과에서만 옛 식과 비교한다(1.2km 이하는 도보). 도보로 고른 구간만 구글 도보로 바꾼다(D-071 ⑧). 버스 제외, 택시 없음.
- 걷기 적게(P2, D-071 ⑦): 걷기 가중치 LESS_WALK_WEIGHT, 도보 분이 LESS_WALK_CAP을 넘는 구간은 도보로 고르지 않는다
  (역 경유 추정, 안 되면 옛 식 전철 추정). 한 번 이동 상한(P2 단계별)은 cost_table이 상한을 넘는 구간 비용을 무한대로 둔다.
- 구글 경로 결과는 응답에만 싣고 저장하지 않는다(D-025, rec_log에 넣지 않음).
- 요청당 도보 호출 상한 MAX_WALK_CALLS: 콘솔 일일 쿼터 ComputeRoutes 300 ÷ 서비스 일일 상한 15회 안.
  P5 여러 날은 요청당 총 MULTI_MAX_WALK_CALLS(날마다 walk_call_shares).
"""
import asyncio
import heapq
import logging
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from app.contract import Leg
from app.recommend import distance_m
from app.repo import PlaceRow, StationRow

log = logging.getLogger(__name__)

WALK_MAX_M = 1200
DETOUR = 1.3           # 직선 → 실제 길 [조정]
WALK_M_PER_MIN = 80
TRANSIT_M_PER_MIN = 500
TRANSIT_BASE_MIN = 10  # 역 데이터를 못 쓸 때의 옛 식(정본 7번)
# R5 역 경유 계수 [제안] — 구글 지도 대중교통 10구간 눈 비교로 [조정]
STATION_MAX_M = 1000    # 장소에서 역까지 직선 이보다 멀면 그 역은 안 씀(도보 약 16분 넘음)
STATION_CANDIDATES = 3  # 양 끝 가까운 역 몇 곳씩 조합해 볼지(가장 가까운 역이 다른 노선일 때 대비)
BOARD_MIN = 5           # 개찰·승강장 이동 약 2분 + 평균 대기 약 3분(오사카 메트로 낮 배차 3~8분의 절반 안팎)
RAIL_M_PER_MIN = 550    # 표정속도 약 33km/h(정차 포함, 도심 지하철 평균 수준)
RAIL_DETOUR = 1.2       # 직선 → 선로 길이
TRANSFER_MIN = 6        # 두 역 노선이 다를 때 환승 1회(갈아타기 걷기 + 대기)
UNKNOWN_TRANSFER_MIN = 3  # 어느 한쪽 노선을 모를 때(환승 확률 절반으로 봄)
WALK_WEIGHT = 1.0   # [제안] P3 걷기 가중치 기본값. P2 '걷기 적게'가 키운다(도보 비용 = 도보 분 × 가중치)
LESS_WALK_WEIGHT = 2.0  # (민규 2026-12-10) P2 '걷기 적게' 걷기 가중치(fixture 40사례: 도보 21.4→7.3분, 총 이동 52.3→55.0분)
LESS_WALK_CAP = 10      # (민규 2026-12-10) P2 '걷기 적게' 도보 상한(분, 가중치 적용 전 도보 추정 분)
TIE_MIN = 2         # [제안] 두 수단 비용 차이가 이 분 안이면 환승 적은 쪽, 같으면 느리지 않은 전철(계획 '2~3분'의 아래쪽)
MAX_WALK_CALLS = 7     # 장소 최대 7곳 = 구간 최대 7개
# P5 여러 날: 요청당 구글 도보 교체 총 상한(날마다 고르게 나눔, 넘는 도보 구간은 추정 그대로 estimated=True).
# 일일 쿼터 ComputeRoutes 300 ÷ 서비스 일일 상한 15회 = 20 안(계산: 5_구현계획 P5 줄)
MULTI_MAX_WALK_CALLS = 14


def walk_call_shares(days: int, total: int = MULTI_MAX_WALK_CALLS) -> list[int]:
    """P5: 날마다 도보 교체 상한(total을 고르게, 나머지는 앞 날부터). 하루 상한 MAX_WALK_CALLS를 넘지 않는다."""
    return [min(MAX_WALK_CALLS, total // days + (1 if i < total % days else 0)) for i in range(days)]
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
    walk_calls: int = 0
    walk_failures: int = 0


def _maps_url(a: tuple, b: tuple, mode: str) -> str:
    return (f"https://www.google.com/maps/dir/?api=1&origin={a[0]:.6f},{a[1]:.6f}"
            f"&destination={b[0]:.6f},{b[1]:.6f}&travelmode={mode}")


def walk_minutes(d: float) -> int:
    """도보 추정 분(직선×1.3 ÷ 80m/분)."""
    return math.ceil(d * DETOUR / WALK_M_PER_MIN)


def walking(less_walking: bool) -> tuple[float, int | None]:
    """(걷기 가중치, 도보 상한 분). 걷기 적게가 꺼져 있으면 P3 기본값·상한 없음."""
    return (LESS_WALK_WEIGHT, LESS_WALK_CAP) if less_walking else (WALK_WEIGHT, None)


def old_transit_minutes(d: float) -> int:
    """옛 식 전철 추정(역 데이터를 못 쓸 때): 10분 + 직선×1.3 ÷ 500m/분."""
    return TRANSIT_BASE_MIN + math.ceil(d * DETOUR / TRANSIT_M_PER_MIN)


def estimate_minutes(d: float) -> int:
    """직선 거리만으로: 1.2km 이하 도보 추정, 초과는 옛 전철 식(역 데이터를 못 쓸 때의 대체)."""
    if d <= WALK_MAX_M:
        return walk_minutes(d)
    return old_transit_minutes(d)


Near = list[tuple[float, StationRow]]


def nearby_stations(p: tuple, stations: Sequence[StationRow]) -> Near:
    """p에서 가까운 역 STATION_CANDIDATES곳 중 직선 STATION_MAX_M 안인 것, (거리, 역)."""
    near = heapq.nsmallest(STATION_CANDIDATES, ((distance_m(p, (s.lat, s.lng)), s) for s in stations),
                           key=lambda x: x[0])
    return [x for x in near if x[0] <= STATION_MAX_M]


def same_line(a: Sequence[str], b: Sequence[str]) -> bool | None:
    """두 역이 같은 노선에 있는지. 노선 이름끼리, 역 번호 기호("ref:M")끼리만 비교한다.
    이름은 표기 차이("御堂筋線" ↔ "大阪市営地下鉄御堂筋線")를 한쪽이 다른 쪽으로 끝나면(짧은 쪽 4자 이상 — "大阪線"↔"南大阪線"
    오판 방지) 같다고 본다. 어느 쪽이 맞으면 True, 같은 종류가 양쪽에 다 있는데 안 맞으면 False, 비교할 같은 종류가 없으면 None.
    알려진 한계: 한 글자 기호는 회사가 달라도 같을 수 있다(JR 大阪 "A47"과 긴테쓰 "A04").
    """
    na, nb = [x for x in a if not x.startswith("ref:")], [y for y in b if not y.startswith("ref:")]
    ra, rb = set(a) - set(na), set(b) - set(nb)
    if any(x == y or (min(len(x), len(y)) >= 4 and (x.endswith(y) or y.endswith(x))) for x in na for y in nb) or ra & rb:
        return True
    return False if (na and nb) or (ra and rb) else None


@dataclass(frozen=True)
class Transit:
    minutes: int
    transfers: float  # 같은 노선 0 · 다른 노선 1 · 모름 0.5
    walk_m: float     # 역까지·역에서 걷는 직선 거리 합


def via_stations(near_a: Near, near_b: Near, direct_m: float | None = None) -> Transit | None:
    """장소→역 도보 + 타는 시간 + 역간 전철 + 환승 가산 + 역→장소 도보, 역 쌍 중 가장 짧은 것. 쓸 쌍이 없으면 None.
    direct_m(두 장소 직선 거리): 역까지·역에서 걷는 직선 합이 이 이상인 쌍은 쓰지 않는다(바로 걷는 것보다 역까지 더 걷는
    전철 — 직선 662m 구간에 역 도보 830m + 환승으로 26분이 나오던 역설)."""
    best = None
    for da, sa in near_a:
        for db, sb in near_b:
            if sa.id == sb.id or (direct_m is not None and da + db >= direct_m):
                continue
            share = same_line(sa.lines, sb.lines)
            transfers = 0.0 if share else 1.0 if share is False else 0.5
            transfer = 0 if share else TRANSFER_MIN if share is False else UNKNOWN_TRANSFER_MIN
            t = ((da + db) * DETOUR / WALK_M_PER_MIN + BOARD_MIN
                 + distance_m((sa.lat, sa.lng), (sb.lat, sb.lng)) * RAIL_DETOUR / RAIL_M_PER_MIN + transfer)
            if best is None or t < best[0]:
                best = (t, transfers, da + db)
    return None if best is None else Transit(math.ceil(best[0]), best[1], best[2])


@dataclass(frozen=True)
class LegChoice:
    mode: str      # "walk" | "transit_est"
    minutes: int   # 고른 수단의 추정 분(화면 구간)
    cost: float    # 탐색 비용(도보면 분 × 걷기 가중치)


def leg_choice(d: float, near_a: Near, near_b: Near, walk_weight: float = WALK_WEIGHT,
               walk_cap: int | None = None) -> LegChoice:
    """P3: 도보 분 × 가중치와 전철 추정 분 중 작은 쪽. 차이가 TIE_MIN 안이면 환승 적은 쪽, 같으면 전철이 느리지 않을 때만 전철.
    walk_cap(P2 걷기 적게): 도보 분이 이보다 크면 도보를 고르지 않는다."""
    walk = walk_minutes(d)
    t = via_stations(near_a, near_b, direct_m=d)
    if walk_cap is not None and walk > walk_cap:
        m = t.minutes if t else old_transit_minutes(d)
        return LegChoice("transit_est", m, float(m))
    if t is None:
        if d <= WALK_MAX_M:
            return LegChoice("walk", walk, walk * walk_weight)
        t = Transit(estimate_minutes(d), 0.5, 0.0)  # 옛 식: 노선을 모름
    w_cost = walk * walk_weight
    if abs(w_cost - t.minutes) <= TIE_MIN:
        # 환승 적은 쪽(도보 0). 환승 수가 같으면 전철은 실제 분이 도보 이하일 때만(민규 2026-12-09: 느린 전철 없음)
        take_walk = t.transfers > 0 or t.minutes > walk
    else:
        take_walk = w_cost < t.minutes
    return LegChoice("walk", walk, w_cost) if take_walk else LegChoice("transit_est", t.minutes, float(t.minutes))


def _estimated_leg(frm: str, to: str, a: tuple, b: tuple, c: LegChoice) -> Leg:
    d = distance_m(a, b)
    walk = c.mode == "walk"
    return Leg(**{"from": frm, "to": to, "mode": c.mode, "minutes": c.minutes,
                  "meters": round(d * DETOUR), "polyline": None, "estimated": True,
                  "maps_url": _maps_url(a, b, "walking" if walk else "transit")})


Choices = dict[tuple[str, str], LegChoice]


def choice_table(pts: dict[str, tuple], stations: Sequence[StationRow],
                 walk_weight: float = WALK_WEIGHT, walk_cap: int | None = None) -> Choices:
    """모든 지점 쌍의 구간 수단(가까운 역은 지점마다 한 번만 찾는다)."""
    near = {k: nearby_stations(p, stations) for k, p in pts.items()}
    return {(a, b): leg_choice(distance_m(pts[a], pts[b]), near[a], near[b], walk_weight, walk_cap)
            for a in pts for b in pts if a != b}


def cost_table(choices: Choices, leg_cap: float | None = None) -> dict[tuple[str, str], float]:
    """탐색(search)용 이동 비용표. leg_cap(P2): 고른 수단의 추정 분이 상한을 넘는 구간은 무한대(그 구간을 쓰는 루트는 못 고름)."""
    return {k: c.cost if leg_cap is None or c.minutes <= leg_cap else math.inf for k, c in choices.items()}


def minutes_table(pts: dict[str, tuple], stations: Sequence[StationRow],
                  walk_weight: float = WALK_WEIGHT) -> dict[tuple[str, str], float]:
    """탐색(search)용 이동 비용표: 모든 지점 쌍의 고른 수단 비용(P3, 상한 없음)."""
    return cost_table(choice_table(pts, stations, walk_weight))


async def plan(start: dict, stops: Sequence[PlaceRow], walker: WalkRouter, *,
               walk_timeout_s: float = WALK_TIMEOUT_S, max_walk_calls: int = MAX_WALK_CALLS, on_walk_calls=None,
               stations: Sequence[StationRow] = (), walk_weight: float = WALK_WEIGHT,
               walk_cap: int | None = None) -> RoutePlan:
    """stops는 방문 순서대로(search가 정함). 구간 수단은 탐색과 같은 선택(P3), 도보로 고른 구간만 구글 도보로 바꾼다(병렬, 앞 구간부터 상한까지).
    시각·체류는 없다(P1c, D-071 ⑩)."""
    pts = {"start": (start["lat"], start["lng"])} | {r.id: (r.lat, r.lng) for r in stops}
    order = [r.id for r in stops]
    seq = ["start", *order]
    near = {k: nearby_stations(p, stations) for k, p in pts.items()}
    legs = [_estimated_leg(a, b, pts[a], pts[b], leg_choice(distance_m(pts[a], pts[b]), near[a], near[b], walk_weight,
                                                     walk_cap))
            for a, b in zip(seq, seq[1:])]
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

    return RoutePlan(order=order, legs=legs,
                     walk_calls=len(walk_idx), walk_failures=failures)
