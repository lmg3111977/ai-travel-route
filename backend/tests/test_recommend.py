"""S3 1차 추천 규칙(4_설계 정본 1·2·4·8번)의 결정적 시험. DB·네트워크 없음."""
import random
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path

import pytest

from app import recommend
from app.contract import RouteRequest, jst_today
from app.repo import FixtureRepository

FIXTURE = Path(__file__).resolve().parent.parent / "app" / "fixtures" / "osaka_places.json"
REPO = FixtureRepository(FIXTURE)
CITY = REPO.cities()[0]
START = CITY.start_points["namba"]  # P4: 필터는 고른 출발점 좌표를 받는다
ROWS = REPO.places("osaka")


def next_weekday(iso: int) -> date:
    d = jst_today() + timedelta(days=1)
    while d.isoweekday() != iso:
        d += timedelta(days=1)
    return d


def req(**kw) -> RouteRequest:
    base = dict(trip_date=next_weekday(4), duration="full", start_point="namba", budget="high", companion="solo",
                themes=["sight", "food", "cafe"], lesser_known="mid")
    base.update(kw)
    return RouteRequest(**base)


def ids(rows):
    return {r.id for r in rows}


# --- 1번 SQL 필터 ---

def test_closed_day_excludes_place_on_that_weekday():
    monday = req(trip_date=next_weekday(1))
    tuesday = req(trip_date=next_weekday(2))
    # pl_fx_07 덴노지 공원: closed_days [1](월)
    assert "pl_fx_07" not in ids(recommend.filter_places(ROWS, monday, START))
    assert "pl_fx_07" in ids(recommend.filter_places(ROWS, tuesday, START))


def test_unknown_closed_days_pass_and_are_marked():
    rows = recommend.filter_places(ROWS, req(), START)
    row = next(r for r in rows if r.id == "pl_fx_22")  # closed_days NULL
    assert recommend.closed_unknown(row)
    assert not recommend.closed_unknown(next(r for r in rows if r.id == "pl_fx_13"))


@pytest.mark.parametrize("budget, max_band", [("low", 1), ("mid", 2), ("high", 3)])
def test_budget_filter_keeps_null_price(budget, max_band):
    rows = recommend.filter_places(ROWS, req(budget=budget), START)
    assert all(r.price_band is None or r.price_band <= max_band for r in rows)
    assert any(r.price_band is None for r in rows)  # 가격 미확인은 통과


def test_theme_filter():
    rows = recommend.filter_places(ROWS, req(themes=["cafe"]), START)
    assert rows and {r.theme for r in rows} == {"cafe"}


@pytest.mark.parametrize("duration, km", [("half", 3.0), ("full", 6.0)])
def test_distance_from_start_point(duration, km):
    start = CITY.start_points["namba"]
    rows = recommend.filter_places(ROWS, req(duration=duration), START)
    assert all(recommend.distance_m(start, (r.lat, r.lng)) <= km * 1000 for r in rows)
    far = ids(ROWS) - ids(recommend.filter_places(ROWS, req(duration=duration), START))
    assert "pl_fx_12" in far  # 덴포잔(난바에서 약 7km)


# --- 2번 후보 20곳 ---

def test_candidates_are_twenty_and_respect_lesser_known_quota():
    pool = recommend.filter_places(ROWS, req(), START)
    for level, quota in [("low", 4), ("mid", 10), ("high", 14)]:
        cands = recommend.select_candidates(pool, req(lesser_known=level), random.Random(1))
        assert len(cands) == 20 and len(ids(cands)) == 20
        avail_lk = sum(r.lesser_known for r in pool)
        avail_other = len(pool) - avail_lk
        taken_lk = min(quota, avail_lk)
        shortfall = max(0, (20 - taken_lk) - avail_other)  # 모자란 칸은 다른 칸에서
        assert sum(r.lesser_known for r in cands) == min(avail_lk, taken_lk + shortfall)


def test_candidates_split_themes_evenly_when_enough():
    pool = recommend.filter_places(ROWS, req(themes=["sight", "food"]), START)
    cands = recommend.select_candidates(pool, req(themes=["sight", "food"]), random.Random(3))
    by = {t: sum(r.theme == t for r in cands) for t in ("sight", "food")}
    assert by["sight"] + by["food"] == len(cands)
    assert abs(by["sight"] - by["food"]) <= 2 or len(cands) < 20


def _rich_pool() -> list:
    """테마 3개 × 덜 알려진 곳 여부마다 15곳씩 합성(칸 부족이 없는 넉넉한 풀)."""
    base = ROWS[0]
    return [replace(base, id=f"pl_syn_{t}_{lk}_{i}", theme=t, lesser_known=bool(lk))
            for t in ("sight", "food", "cafe") for lk in (0, 1) for i in range(15)]


@pytest.mark.parametrize("level", ["low", "mid", "high"])
def test_candidates_theme_slots_follow_canon_split(level):
    pool = _rich_pool()
    for seed in range(50):
        cands = recommend.select_candidates(pool, req(lesser_known=level), random.Random(seed))
        assert [sum(r.theme == t for r in cands) for t in ("sight", "food", "cafe")] == [7, 7, 6]
        assert sum(r.lesser_known for r in cands) == recommend.LESSER_KNOWN_QUOTA[level]


@pytest.mark.parametrize("level, lo, hi", [("low", 0, 2), ("mid", 2, 4), ("high", 3, 6)])
def test_allocation_front_follows_lesser_known_quota(level, lo, hi):
    """대체(P1)는 후보 순서로 점수를 매기므로 앞쪽 6곳에도 덜 알려진 곳 비율이 고르게 섞여야 한다."""
    pool = _rich_pool()
    for seed in range(50):
        cands = recommend.select_candidates(pool, req(lesser_known=level), random.Random(seed))
        assert lo <= sum(r.lesser_known for r in cands[:6]) <= hi


def test_candidates_same_seed_same_result_different_seed_differs():
    pool = recommend.filter_places(ROWS, req(), START)
    a = recommend.select_candidates(pool, req(), random.Random(7))
    b = recommend.select_candidates(pool, req(), random.Random(7))
    c = recommend.select_candidates(pool, req(), random.Random(8))
    assert [r.id for r in a] == [r.id for r in b]
    assert [r.id for r in a] != [r.id for r in c]


def test_candidates_short_pool_returns_all_and_under_twelve_raises():
    pool = recommend.filter_places(ROWS, req(), START)[:15]
    assert len(recommend.select_candidates(pool, req(), random.Random(1))) == 15
    with pytest.raises(recommend.NotEnoughCandidates):
        recommend.select_candidates(pool[:11], req(), random.Random(1))


# --- 4번 대체·소개, 8번 체류 기본값 ---

def test_template_intro_has_theme_and_area_and_no_facts():
    row = next(r for r in ROWS if r.id == "pl_fx_04")
    text = recommend.template_intro(row)
    assert "주오구" not in text and "나니와구" in text and "쓰텐카쿠" in text
    assert not any(ch.isdigit() for ch in text)


@pytest.mark.parametrize("text, ok", [
    ("강변을 따라 걷기 좋은 조용한 공원이에요.", True),
    ("벚꽃이 피는 넓은 공원.", True),        # "원"으로 끝나도 가격 아님
    ("1615년에 세운 성이에요.", False),      # 연도
    ("입장료가 저렴해요 ¥600.", False),      # 가격
    ("오사카에서 가장 높은 빌딩이에요.", False),   # R4 평가: 순위 주장
    ("오사카 최고 수준의 오코노미야키예요.", False),
    ("현지인이 많아 한 시간 이상 대기해요.", False),  # 한글 수치
    ("네 가지 스타일을 맛볼 수 있어요.", False),
    ("전망대와 미술관을 한 번에 즐길 수 있어요.", True),  # "한 번에"는 수치 주장 아님
    ("골목 가장자리의 작은 카페예요.", True),         # "가장자리"는 순위 아님
    ("최대한 여유롭게 둘러보기 좋아요.", True),        # 부사 "최대한"
    ("분위기가 한층 더 살아나는 골목이에요.", True),    # 부사 "한층"
    ("", False),
    ("가" * 121, False),
])
def test_ai_intro_rejects_fact_claims(text, ok):
    assert recommend.acceptable_intro(text) is ok


# --- R2a 이미 본 장소(exclude_ids) ---

def test_exclude_ids_are_filtered_out():
    seen = ["pl_fx_01", "pl_fx_02", "pl_fx_10"]
    rows = recommend.filter_places(ROWS, req(exclude_ids=seen), START)
    assert not ids(rows) & set(seen)
    assert ids(rows) == ids(recommend.filter_places(ROWS, req(), START)) - set(seen)


# --- P4 출발점·꼭 갈 곳 이름·장소 검색 ---

@pytest.mark.parametrize("note, ctrl, want", [
    ("난바에서 출발, 숙소는 우메다", "city", ("namba", "note_start")),      # ① 출발지가 숙소보다 먼저
    ("숙소는 우메다, 덴노지 위주로", "city", ("umeda", "note_lodging")),    # ② 숙소가 지역보다 먼저
    ("덴노지 위주로", "city", ("tennoji", "note_area")),                    # ③ 문장이 near면 지역
    ("덴노지 좋아요", "city", None),                                        # 시내 곳곳의 지역 언급은 출발점 아님 → ④ 자동
    ("덴노지 좋아요", "near", ("tennoji", "note_area")),
])
def test_note_start_priority(note, ctrl, want):
    from app import note_parser
    assert recommend.note_start(note_parser.parse(note), ctrl) == want


def test_start_point_uses_city_points_then_area_coords():
    from app import note_parser
    assert recommend.start_point("umeda", CITY).point == {"lat": CITY.start_points["umeda"]["lat"],
                                                          "lng": CITY.start_points["umeda"]["lng"]}
    s = recommend.start_point("tennoji", CITY, "note_area")
    assert (s.lat, s.lng) == note_parser.AREA_COORDS["tennoji"] and s.name_ko == "텐노지" and s.source == "note_area"


@pytest.mark.parametrize("name, want", [("오사카성", "pl_fx_01"), ("도톤보리", "pl_fx_02"), ("호젠지", "pl_fx_09"),
                                        ("天王寺公園", "pl_fx_07"), ("구로몬시장", "pl_fx_13"), ("가", None),
                                        ("엉터리상점", None), ("도톤보리스시집", "pl_fx_24")])  # 들어간 이름 중 가장 긴 것
def test_match_name_exact_before_partial(name, want):
    r = recommend.match_name(name, ROWS)
    assert (r and r.id) == want


def test_search_places_ranks_exact_prefix_inside_area():
    assert [r.id for r in recommend.search_places(ROWS, "도톤보리", 8)] == ["pl_fx_02", "pl_fx_24"]
    # 앞부분(덴노지 공원) → 이름 안(시텐노지) → 구역(덴노지구)
    assert [r.id for r in recommend.search_places(ROWS, "덴노지", 8)] == ["pl_fx_07", "pl_fx_03", "pl_fx_48", "pl_fx_38"]
    hits = recommend.search_places(ROWS, "후쿠시마구", 8)
    assert hits and all(r.area == "후쿠시마구" for r in hits)
    assert recommend.search_places(ROWS, " ", 8) == []


@pytest.mark.parametrize("level", ["low", "mid", "high"])
def test_must_places_take_slots_without_breaking_quota_or_theme_split(level):
    """꼭 갈 곳 3곳이 앞 칸을 차지하면 나머지 17칸을 같은 규칙(몫·테마 칸)으로 채운다 — 잘라서 몫이 깨지지 않게."""
    pool = _rich_pool()
    must = [replace(ROWS[0], id=f"pl_must_{i}", lesser_known=False) for i in range(3)]
    for seed in range(20):
        cands = recommend.select_candidates(pool, req(lesser_known=level), random.Random(seed), must=must)
        rest = cands[3:]
        assert cands[:3] == must and len(cands) == 20
        assert [sum(r.theme == t for r in rest) for t in ("sight", "food", "cafe")] == [6, 6, 5]
        assert sum(r.lesser_known for r in rest) == recommend.LESSER_KNOWN_QUOTA[level]


def test_widen_pool_counts_must_places():
    r = req(range="near", duration="half", themes=["cafe"])  # 반경 안 카페 12곳 미만 → 넓힘
    assert recommend.widen_pool(ROWS, r, START)[2] is True
    must = [f"pl_must_{i}" for i in range(recommend.MIN_CANDIDATES)]  # 꼭 갈 곳을 더하면 12곳 이상
    _, radius, with_must = recommend.widen_pool(ROWS, r, START, must)
    assert with_must is False and radius == recommend.radius_of(r)
