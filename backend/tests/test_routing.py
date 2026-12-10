"""정본 6·7번(S4): 받은 순서 그대로의 구간(순서는 search, P1), 구간 수단(P3: 비용이 작은 쪽, 도보는 구글 Routes)/전철 추정, 도보 실패 시 직선 대체, 타임라인."""
import asyncio
import math

import pytest

from app import routing
from app.recommend import distance_m
from app.repo import PlaceRow, StationRow

START = {"lat": 34.6664, "lng": 135.5010}
DEG_LAT_M = 111_195  # 위도 1도 ≈ 111.2km
DEG_LNG_M = DEG_LAT_M * math.cos(math.radians(START["lat"]))


def place(pid, north_m, east_m=0.0):
    return PlaceRow(id=pid, name_ko=pid, name_local=pid, theme="sight", area=None, price_band=None,
                   stay_min=None, closed_days=(), is_community_pick=False, lesser_known=False,
                   google_place_id=None, lat=START["lat"] + north_m / DEG_LAT_M,
                   lng=START["lng"] + east_m / DEG_LNG_M)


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


def plan(stops, walker=None, **kw):
    return asyncio.run(routing.plan(START, stops, walker or CountingWalker(), **kw))


def test_plan_keeps_given_visit_order():
    """P1: 순서는 search.best_route가 정하고 plan은 받은 순서대로 구간을 만든다(다시 정렬하지 않음)."""
    p = plan([place("far", 900), place("near", 300), place("mid", 600)])
    assert p.order == ["far", "near", "mid"]
    assert p.legs[0].from_ == "start" and p.legs[0].to == "far"
    assert [leg.to for leg in p.legs] == p.order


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
    target = (stops[0].lat, stops[0].lng)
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


def test_plan_has_no_time_fields():
    """D-071 ⑩·P1c: 시각 없는 순서표 — 받은 곳 전부, 타임라인 없음."""
    p = plan([place("a", 400), place("b", 800)])
    assert p.order == ["a", "b"] and len(p.legs) == 2
    assert not hasattr(p, "timeline")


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


def test_walk_chosen_leg_uses_google_walk():
    # P3: 1.2km 이하라도 수단은 비용으로 고른다(전철이 빠른 경우는 아래 P3 테스트). 양 끝에 쓸 역 쌍이 없으면 도보 → 구글 도보
    sts = [station("only", 500, lines=["X線"])]
    walker = CountingWalker(fail_to=set())
    p = plan([place("a", 1000)], walker=walker, stations=sts)
    assert p.legs[0].mode == "walk" and len(walker.calls) == 1


def test_minutes_table_uses_station_estimate():
    # 탐색(search)에 넘기는 이동시간 표도 역 경유 추정을 따른다(역이 멀면 옛 식보다 길다)
    a = place("a", 6000)
    pts = {"start": (START["lat"], START["lng"]), "a": (a.lat, a.lng)}
    sts = [station("s0", -900), station("s1", 6900)]
    new = via(1800, 7800, routing.UNKNOWN_TRANSFER_MIN)
    assert new > routing.estimate_minutes(6000)
    assert routing.minutes_table(pts, [])[("start", "a")] == routing.estimate_minutes(6000)
    assert routing.minutes_table(pts, sts)[("start", "a")] == new


# --- P3 구간 수단·걷기 비용 ---

def near(*sts_and_m):
    """leg_choice에 넘길 (거리, 역) 목록."""
    return [(float(m), s) for s, m in sts_and_m]


def choice(d, lines_a, lines_b, walk_weight=routing.WALK_WEIGHT):
    # 출발 쪽 역은 출발에서 200m, 도착 쪽 역은 도착에서 200m, 두 역 사이 직선 700m(장소 사이 1100m 기준)
    sa, sb = station("sa", 200, lines=lines_a), station("sb", 900, lines=lines_b)
    return routing.leg_choice(d, near((sa, 200)), near((sb, 200)), walk_weight)


def test_short_leg_walks_and_long_leg_takes_transit():
    sts = [station("s0", 200, lines=["X線"]), station("s1", 3200, lines=["X線"])]
    assert one_leg([place("b", 300)], sts).mode == "walk"
    assert one_leg([place("b", 3500)], sts).mode == "transit_est"


def test_short_leg_takes_transit_when_clearly_faster():
    # 1km라도 역이 양 끝 바로 옆이고 같은 노선이면 전철이 2분 넘게 빠르다 → 전철(구글 도보 호출 없음)
    sts = [station("s0", 0, lines=["X線"]), station("s1", 1000, lines=["X線"])]
    walker = CountingWalker(fail_to=set())
    leg = plan([place("a", 1000)], walker=walker, stations=sts).legs[0]
    assert leg.mode == "transit_est" and leg.minutes == via(0, 1000, 0) and not walker.calls


def test_tie_prefers_fewer_transfers_then_faster_transit():
    walk = routing.walk_minutes(1100)  # 18분
    unknown = choice(1100, [], ["X線"])  # 전철 17분(노선 모름 +3) — 2분 안이라 환승 적은 도보
    assert unknown.mode == "walk" and unknown.minutes == walk
    same = choice(1100, ["X線"], ["X線"])  # 전철 14분 — 2분 넘게 빠름
    assert same.mode == "transit_est" and same.minutes == via(400, 700, 0)
    # 환승 수가 같으면(둘 다 0) 전철이 느리지 않을 때 전철: 차이 2분 안의 같은 노선 전철(13분 ≤ 도보 15분)
    close = routing.leg_choice(900, near((station("a", 0, lines=["X線"]), 200)),
                               near((station("b", 500, lines=["X線"]), 200)))
    assert abs(routing.walk_minutes(900) - via(400, 500, 0)) <= routing.TIE_MIN
    assert close.mode == "transit_est" and close.minutes == via(400, 500, 0)


@pytest.mark.parametrize("station_walk_m, mode", [(300, "walk"), (200, "walk"), (150, "transit_est"), (100, "transit_est")])
def test_tie_takes_transit_only_when_not_slower_than_walking(station_walk_m, mode):
    """동률 규칙 수정(민규 2026-12-09): 환승 수가 같아도 전철은 실제 분이 도보 이하일 때만 — 500m에서 1~2분 느린 전철 없음."""
    walk = routing.walk_minutes(500)  # 9분
    t = via(station_walk_m, 500, 0)   # 300m→11분·200m→10분(느림), 150m→9분(같음)·100m→8분(빠름)
    assert abs(walk - t) <= routing.TIE_MIN and (t > walk) == (mode == "walk")
    lines = ["X線"]
    c = routing.leg_choice(500, near((station("a", 0, lines=lines), station_walk_m / 2)),
                           near((station("b", 500, lines=lines), station_walk_m / 2)))
    assert c.mode == mode and c.minutes == (walk if mode == "walk" else t)


def test_tie_cost_is_the_chosen_modes_cost():
    # 느린 쪽(도보 18분)을 골랐으면 탐색 비용도 18(전철 17이 아님) → 탐색과 화면 수단이 어긋나지 않음
    assert choice(1100, [], ["X線"]).cost == routing.walk_minutes(1100)
    a = place("a", 1100)
    pts = {"start": (START["lat"], START["lng"]), "a": (a.lat, a.lng)}
    sts = [station("sa", 200), station("sb", 900, lines=["X線"])]
    assert routing.minutes_table(pts, sts)[("start", "a")] == routing.walk_minutes(1100)
    leg = one_leg([place("a", 1100)], sts)
    assert leg.mode == "walk"


def test_walk_weight_turns_boundary_leg_into_transit():
    diff = (["A線"], ["B線"])  # 전철 20분(환승 +6) vs 도보 18분 → 가중치 1이면 도보
    assert choice(1100, *diff).mode == "walk"
    heavy = choice(1100, *diff, walk_weight=1.5)  # 도보 비용 27 → 전철
    assert heavy.mode == "transit_est" and heavy.cost == heavy.minutes == via(400, 700, routing.TRANSFER_MIN)
    a = place("a", 1100)
    pts = {"start": (START["lat"], START["lng"]), "a": (a.lat, a.lng)}
    sts = [station("sa", 200, lines=["A線"]), station("sb", 900, lines=["B線"])]
    assert routing.minutes_table(pts, sts, walk_weight=1.5)[("start", "a")] == heavy.cost
    p = plan([place("a", 1100)], stations=sts, walk_weight=1.5)
    assert p.legs[0].mode == "transit_est"


def test_walk_minutes_matches_old_short_estimate():
    assert all(routing.walk_minutes(d) == routing.estimate_minutes(d) for d in (0, 100, 799, 1200))


def test_less_walking_weight_and_cap():
    assert routing.walking(False) == (routing.WALK_WEIGHT, None)
    weight, cap = routing.walking(True)
    assert (weight, cap) == (routing.LESS_WALK_WEIGHT, routing.LESS_WALK_CAP) and weight > routing.WALK_WEIGHT


def test_less_walking_never_walks_over_cap():
    """P2 걷기 적게: 도보 분이 상한을 넘으면 역이 없어도 도보로 고르지 않는다(옛 식 전철 추정)."""
    weight, cap = routing.walking(True)
    d = 920
    assert routing.walk_minutes(d) > cap
    assert routing.leg_choice(d, [], []).mode == "walk"
    c = routing.leg_choice(d, [], [], weight, cap)
    assert c.mode == "transit_est" and c.minutes == c.cost == routing.old_transit_minutes(d)
    assert routing.leg_choice(300, [], [], weight, cap).mode == "walk"
    p = plan([place("a", 920), place("b", 1220)], walk_weight=weight, walk_cap=cap)
    assert [lg.mode for lg in p.legs] == ["transit_est", "walk"]


def test_cost_table_makes_legs_over_cap_infinite():
    a, b = place("a", 300), place("b", 3000)
    pts = {"start": (START["lat"], START["lng"]), "a": (a.lat, a.lng), "b": (b.lat, b.lng)}
    ch = routing.choice_table(pts, [])
    capped = routing.cost_table(ch, 10)
    assert capped[("start", "a")] == ch[("start", "a")].cost
    assert capped[("start", "b")] == math.inf and ch[("start", "b")].minutes > 10
    assert routing.cost_table(ch) == routing.minutes_table(pts, [])


# --- 극한 점검: 짧은 구간의 역 경유 역설 ---

def test_station_pair_walking_more_than_direct_distance_is_not_used():
    """장소 사이 직선 662m인데 역까지·역에서 걷는 직선 합이 830m면 역 경유를 쓰지 않는다(바로 걷는 쪽이 짧다)."""
    sa, sb = station("sa", 0, lines=["X線"]), station("sb", 600, lines=["Y線"])
    assert routing.via_stations(near((sa, 400)), near((sb, 430)), direct_m=662) is None
    assert routing.via_stations(near((sa, 400)), near((sb, 430))) is not None  # 거리를 안 주면 예전 그대로
    assert routing.via_stations(near((sa, 200)), near((sb, 200)), direct_m=662) is not None


def test_less_walking_short_leg_over_cap_is_not_a_long_station_detour():
    """걷기 적게: 662m(도보 11분 > 상한 10분) 구간이 역 도보 830m + 환승 26분이 아니라 옛 식 전철 추정 12분."""
    sa, sb = station("sa", 0, lines=["X線"]), station("sb", 600, lines=["Y線"])
    c = routing.leg_choice(662, near((sa, 400)), near((sb, 430)), *routing.walking(True))
    assert c.mode == "transit_est" and c.minutes == routing.old_transit_minutes(662) == 12
    assert routing.walk_minutes(662) > routing.LESS_WALK_CAP  # 도보 상한 불변식은 그대로(도보를 고르지 않음)
