"""정본 6·7번(구글 없이 직선 추정). S4에서 1.2km 이하 도보를 구글 Routes로 바꾼다."""
from app import routing
from app.repo import PlaceRow

START = {"lat": 34.6664, "lng": 135.5010}
DEG_LAT_M = 111_195  # 위도 1도 ≈ 111.2km


def place(pid, north_m, stay=60, theme="sight"):
    return (PlaceRow(id=pid, name_ko=pid, name_local=pid, theme=theme, area=None, price_band=None,
                     stay_min=stay, closed_days=(), is_community_pick=False, lesser_known=False,
                     google_place_id=None, lat=START["lat"] + north_m / DEG_LAT_M, lng=START["lng"]), stay)


def test_order_minimizes_travel_from_start():
    plan = routing.plan(START, [place("far", 900), place("near", 300), place("mid", 600)], "10:00", "full")
    assert plan.order == ["near", "mid", "far"]
    assert plan.legs[0].from_ == "start" and plan.legs[0].to == "near"
    assert [leg.to for leg in plan.legs] == plan.order


def test_leg_mode_walk_up_to_1200m_else_transit_estimate():
    plan = routing.plan(START, [place("a", 1000), place("b", 3500)], "10:00", "full")
    walk, transit = plan.legs
    assert walk.mode == "walk" and walk.minutes == 17          # 1000×1.3÷80 = 16.25 → 17
    assert transit.mode == "transit_est" and transit.estimated
    assert transit.minutes == 10 + 7                           # 2500×1.3÷500 = 6.5 → 7
    assert "travelmode=transit" in transit.maps_url
    assert walk.polyline is None


def test_timeline_adds_travel_and_stay():
    plan = routing.plan(START, [place("a", 1000, stay=30)], "10:00", "half")
    assert plan.timeline[0].arrive == "10:17" and plan.timeline[0].depart == "10:47"


def test_overflow_removes_shortest_stay_first():
    stops = [place("a", 400, stay=120), place("b", 800, stay=45), place("c", 1200, stay=90)]
    plan = routing.plan(START, stops, "10:00", "half")  # 4시간 = 240분
    assert plan.removed == ["b"]
    assert sorted(plan.order) == ["a", "c"]


def test_never_removes_last_place():
    plan = routing.plan(START, [place("a", 400, stay=300)], "10:00", "half")
    assert plan.order == ["a"] and plan.removed == []
