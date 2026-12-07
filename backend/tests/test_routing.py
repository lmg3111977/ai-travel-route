"""정본 6·7번(S4): 전수 탐색 순서, 1.2km 기준 도보(구글 Routes)/전철 추정 분기, 도보 실패 시 직선 대체, 타임라인."""
import asyncio
import itertools
import math
import random

import pytest

from app import routing
from app.recommend import distance_m
from app.repo import PlaceRow, StationRow

START = {"lat": 34.6664, "lng": 135.5010}
DEG_LAT_M = 111_195  # 위도 1도 ≈ 111.2km
DEG_LNG_M = DEG_LAT_M * math.cos(math.radians(START["lat"]))


def place(pid, north_m, stay=60, east_m=0.0):
    row = PlaceRow(id=pid, name_ko=pid, name_local=pid, theme="sight", area=None, price_band=None,
                   stay_min=stay, closed_days=(), is_community_pick=False, lesser_known=False,
                   google_place_id=None, lat=START["lat"] + north_m / DEG_LAT_M,
                   lng=START["lng"] + east_m / DEG_LNG_M)
    return row, stay


class CountingWalker:
    """가짜 Routes: 호출을 세고, 지정한 목적지는 실패시킨다."""
    real_calls = False

    def __init__(self, fail_to=(), minutes=None, delay_s=0.0):
        self.calls = []
        self.fail_to = set(fail_to)
        self.minutes = minutes
        self.delay_s = delay_s

    async def walk(self, a, b):
        self.calls.append((a, b))
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        if b in self.fail_to:
            raise RuntimeError("routes down")
        d = distance_m(a, b)
        return routing.WalkResult(minutes=self.minutes or math.ceil(d / 70), meters=round(d * 1.2),
                                  polyline=routing.encode_polyline([a, b]))


def plan(stops, start_time="10:00", duration="full", walker=None, **kw):
    return asyncio.run(routing.plan(START, stops, start_time, duration, walker or CountingWalker(), **kw))


def test_order_minimizes_travel_from_start():
    p = plan([place("far", 900), place("near", 300), place("mid", 600)])
    assert p.order == ["near", "mid", "far"]
    assert p.legs[0].from_ == "start" and p.legs[0].to == "near"
    assert [leg.to for leg in p.legs] == p.order


def test_fits_compares_estimated_travel_plus_stay_with_window():
    near = [place("a", 300, 60), place("b", 600, 60)]
    assert routing.fits(START, near, "half")
    assert not routing.fits(START, [place("a", 300, 200), place("b", 600, 60)], "half")  # 체류만 260분 > 240
    assert routing.fits(START, [place("a", 300, 200), place("b", 600, 60)], "full")


def test_exhaustive_search_matches_brute_force_minimum():
    rng = random.Random(7)
    stops = [place(f"p{i}", rng.uniform(-3000, 3000), 30, rng.uniform(-3000, 3000)) for i in range(6)]
    p = plan(stops)
    pts = {"start": (START["lat"], START["lng"])} | {r.id: (r.lat, r.lng) for r, _ in stops}

    def total(order):
        seq = ["start", *order]
        return sum(routing.estimate_minutes(distance_m(pts[a], pts[b])) for a, b in zip(seq, seq[1:]))

    best = min(total(o) for o in itertools.permutations([r.id for r, _ in stops]))
    assert total(p.order) == best


def test_walk_leg_up_to_1200m_uses_google_polyline():
    walker = CountingWalker(minutes=11)
    p = plan([place("a", 1000)], walker=walker)
    (leg,) = p.legs
    assert leg.mode == "walk" and not leg.estimated
    assert leg.minutes == 11 and leg.polyline and leg.meters == round(distance_m(walker.calls[0][0], walker.calls[0][1]) * 1.2)
    assert "travelmode=walking" in leg.maps_url
    assert len(walker.calls) == 1


def test_leg_over_1200m_is_transit_estimate_with_link_and_no_google_call():
    walker = CountingWalker()
    p = plan([place("b", 3500)], walker=walker)
    (leg,) = p.legs
    assert leg.mode == "transit_est" and leg.estimated and leg.polyline is None
    assert leg.minutes == 10 + math.ceil(3500 * 1.3 / 500)      # 10분 + 직선×1.3÷500m/분
    assert leg.meters == round(3500 * 1.3)
    assert "travelmode=transit" in leg.maps_url
    assert walker.calls == []


def test_walk_failure_falls_back_to_straight_estimate():
    stops = [place("a", 1000)]
    target = (stops[0][0].lat, stops[0][0].lng)
    p = plan(stops, walker=CountingWalker(fail_to={target}))
    (leg,) = p.legs
    assert leg.mode == "walk" and leg.estimated and leg.polyline is None
    assert leg.minutes == math.ceil(1000 * 1.3 / 80)            # 직선×1.3÷80m/분
    assert "travelmode=walking" in leg.maps_url
    assert p.walk_failures == 1


def test_walk_timeout_falls_back():
    p = plan([place("a", 500)], walker=CountingWalker(delay_s=1), walk_timeout_s=0.05)
    assert p.legs[0].estimated and p.legs[0].polyline is None and p.walk_failures == 1


def test_walk_calls_are_capped_per_request():
    stops = [place(f"p{i}", 300 * (i + 1)) for i in range(4)]   # 300m 간격 → 도보 구간 4개
    walker = CountingWalker()
    p = plan(stops, walker=walker, max_walk_calls=2)
    assert len(walker.calls) == 2
    assert [leg.estimated for leg in p.legs] == [False, False, True, True]
    assert p.walk_calls == 2


def test_default_cap_fits_daily_quota():
    # ComputeRoutes 일일 쿼터 300 ÷ 서비스 일일 상한 15회 = 20 → 요청당 상한은 그 아래
    assert routing.MAX_WALK_CALLS * 15 <= 300


def test_timeline_uses_google_walk_minutes_and_stay():
    p = plan([place("a", 1000, stay=30)], start_time="10:00", duration="half", walker=CountingWalker(minutes=12))
    assert p.timeline[0].arrive == "10:12" and p.timeline[0].depart == "10:42"


def test_overflow_removes_shortest_stay_first():
    stops = [place("a", 400, stay=120), place("b", 800, stay=45), place("c", 1200, stay=90)]
    p = plan(stops, duration="half")  # 4시간 = 240분
    assert p.removed == ["b"]
    assert sorted(p.order) == ["a", "c"]


def test_never_removes_last_place():
    p = plan([place("a", 400, stay=300)], duration="half")
    assert p.order == ["a"] and p.removed == []


@pytest.mark.parametrize("pts", [[(34.0, 135.0), (34.00001, 135.00002)],
                                 [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]])
def test_encode_polyline_round_trips(pts):
    assert routing.decode_polyline(routing.encode_polyline(pts)) == [(round(a, 5), round(b, 5)) for a, b in pts]


def test_encode_polyline_matches_google_example():
    assert routing.encode_polyline([(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]) == "_p~iF~ps|U_ulLnnqC_mqNvxq`@"


def test_fake_walker_returns_polyline_from_a_to_b():
    a, b = (34.6664, 135.5010), (34.6700, 135.5030)
    r = asyncio.run(routing.FakeWalkRouter().walk(a, b))
    path = routing.decode_polyline(r.polyline)
    assert path[0] == (round(a[0], 5), round(a[1], 5)) and path[-1] == (round(b[0], 5), round(b[1], 5))
    assert r.minutes > 0 and r.meters >= distance_m(a, b)


# --- R5 역 경유 전철 추정 ---

def station(sid, north_m, east_m=0.0, lines=()):
    return StationRow(id=sid, name_ja=sid, name_ko=None, lat=START["lat"] + north_m / DEG_LAT_M,
                      lng=START["lng"] + east_m / DEG_LNG_M, lines=tuple(lines))


def via(walk_m, ride_m, transfer):
    return math.ceil(walk_m * routing.DETOUR / routing.WALK_M_PER_MIN + routing.BOARD_MIN
                     + ride_m * routing.RAIL_DETOUR / routing.RAIL_M_PER_MIN + transfer)


def one_leg(stops, stations):
    p = plan(stops, stations=stations)
    (leg,) = p.legs
    return leg


def test_transit_leg_goes_via_nearest_stations_on_same_line():
    sts = [station("s0", 200, lines=["御堂筋線"]), station("s1", 3200, lines=["大阪市営地下鉄御堂筋線"])]
    leg = one_leg([place("b", 3500)], sts)
    assert leg.mode == "transit_est" and leg.estimated and leg.polyline is None
    assert leg.minutes == via(200 + 300, 3000, 0)
    assert "travelmode=transit" in leg.maps_url and leg.meters == round(3500 * 1.3)


def test_different_lines_add_transfer_and_unknown_lines_add_half():
    far = [place("b", 3500)]
    diff = [station("s0", 200, lines=["南海本線"]), station("s1", 3200, lines=["阪神本線"])]
    unknown = [station("s0", 200), station("s1", 3200, lines=["阪神本線"])]
    assert one_leg(far, diff).minutes == via(500, 3000, routing.TRANSFER_MIN)
    assert one_leg(far, unknown).minutes == via(500, 3000, routing.UNKNOWN_TRANSFER_MIN)


def test_picks_fastest_station_pair_among_candidates():
    # 출발 바로 옆 역은 다른 노선, 조금 먼 역은 같은 노선 → 환승 없는 쪽이 빠르면 그쪽
    sts = [station("near_x", 50, lines=["A線"]), station("far_y", 300, lines=["B線"]),
           station("dest_y", 3400, lines=["B線"])]
    assert one_leg([place("b", 3500)], sts).minutes == via(300 + 100, 3100, 0)


def test_station_too_far_falls_back_to_old_formula():
    sts = [station("s0", -routing.STATION_MAX_M - 100), station("s1", 3400)]
    assert one_leg([place("b", 3500)], sts).minutes == routing.estimate_minutes(3500)


def test_same_station_on_both_ends_falls_back():
    sts = [station("only", 650)]  # 1.3km 떨어진 두 곳 모두 1km 안의 역이 이 하나뿐
    assert one_leg([place("b", 1300)], sts).minutes == routing.estimate_minutes(1300)


def test_no_station_data_keeps_old_formula():
    assert one_leg([place("b", 3500)], []).minutes == routing.estimate_minutes(3500)


def test_walk_legs_ignore_stations():
    sts = [station("s0", 0, lines=["X線"]), station("s1", 1000, lines=["X線"])]
    walker = CountingWalker(fail_to=set())
    p = plan([place("a", 1000)], walker=walker, stations=sts)
    assert p.legs[0].mode == "walk" and len(walker.calls) == 1


def test_order_and_fits_use_station_estimate():
    # 역 경유가 옛 식보다 훨씬 길면(역이 멀어 도보가 길다) 시간창 판단도 그걸 따른다
    stops = [place("a", 6000, stay=200)]
    sts = [station("s0", -900), station("s1", 6900)]
    old = routing.estimate_minutes(6000)
    new = via(1800, 7800, routing.UNKNOWN_TRANSFER_MIN)
    assert new > old and old + 200 <= 240 < new + 200
    assert routing.fits(START, stops, "half")
    assert not routing.fits(START, stops, "half", stations=sts)
