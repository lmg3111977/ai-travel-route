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
    assert "pl_fx_07" not in ids(recommend.filter_places(ROWS, monday, CITY))
    assert "pl_fx_07" in ids(recommend.filter_places(ROWS, tuesday, CITY))


def test_unknown_closed_days_pass_and_are_marked():
    rows = recommend.filter_places(ROWS, req(), CITY)
    row = next(r for r in rows if r.id == "pl_fx_22")  # closed_days NULL
    assert recommend.closed_unknown(row)
    assert not recommend.closed_unknown(next(r for r in rows if r.id == "pl_fx_13"))


@pytest.mark.parametrize("budget, max_band", [("low", 1), ("mid", 2), ("high", 3)])
def test_budget_filter_keeps_null_price(budget, max_band):
    rows = recommend.filter_places(ROWS, req(budget=budget), CITY)
    assert all(r.price_band is None or r.price_band <= max_band for r in rows)
    assert any(r.price_band is None for r in rows)  # 가격 미확인은 통과


def test_theme_filter():
    rows = recommend.filter_places(ROWS, req(themes=["cafe"]), CITY)
    assert rows and {r.theme for r in rows} == {"cafe"}


@pytest.mark.parametrize("duration, km", [("half", 3.0), ("full", 6.0)])
def test_distance_from_start_point(duration, km):
    start = CITY.start_points["namba"]
    rows = recommend.filter_places(ROWS, req(duration=duration), CITY)
    assert all(recommend.distance_m(start, (r.lat, r.lng)) <= km * 1000 for r in rows)
    far = ids(ROWS) - ids(recommend.filter_places(ROWS, req(duration=duration), CITY))
    assert "pl_fx_12" in far  # 덴포잔(난바에서 약 7km)


# --- 2번 후보 20곳 ---

def test_candidates_are_twenty_and_respect_lesser_known_quota():
    pool = recommend.filter_places(ROWS, req(), CITY)
    for level, quota in [("low", 4), ("mid", 10), ("high", 14)]:
        cands = recommend.select_candidates(pool, req(lesser_known=level), random.Random(1))
        assert len(cands) == 20 and len(ids(cands)) == 20
        avail_lk = sum(r.lesser_known for r in pool)
        avail_other = len(pool) - avail_lk
        taken_lk = min(quota, avail_lk)
        shortfall = max(0, (20 - taken_lk) - avail_other)  # 모자란 칸은 다른 칸에서
        assert sum(r.lesser_known for r in cands) == min(avail_lk, taken_lk + shortfall)


def test_candidates_split_themes_evenly_when_enough():
    pool = recommend.filter_places(ROWS, req(themes=["sight", "food"]), CITY)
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
def test_fallback_front_follows_lesser_known_quota(level, lo, hi):
    pool = _rich_pool()
    for seed in range(50):
        cands = recommend.select_candidates(pool, req(lesser_known=level), random.Random(seed))
        picks, _ = recommend.fallback_picks(cands, "full")
        assert lo <= sum(r.lesser_known for r in picks) <= hi


def test_candidates_same_seed_same_result_different_seed_differs():
    pool = recommend.filter_places(ROWS, req(), CITY)
    a = recommend.select_candidates(pool, req(), random.Random(7))
    b = recommend.select_candidates(pool, req(), random.Random(7))
    c = recommend.select_candidates(pool, req(), random.Random(8))
    assert [r.id for r in a] == [r.id for r in b]
    assert [r.id for r in a] != [r.id for r in c]


def test_candidates_short_pool_returns_all_and_under_twelve_raises():
    pool = recommend.filter_places(ROWS, req(), CITY)[:15]
    assert len(recommend.select_candidates(pool, req(), random.Random(1))) == 15
    with pytest.raises(recommend.NotEnoughCandidates):
        recommend.select_candidates(pool[:11], req(), random.Random(1))


# --- 4번 대체·소개, 8번 체류 기본값 ---

def test_fallback_takes_top_of_allocation_order():
    pool = recommend.filter_places(ROWS, req(), CITY)
    cands = recommend.select_candidates(pool, req(), random.Random(1))
    picks, spares = recommend.fallback_picks(cands, "full")
    assert picks == cands[:recommend.FALLBACK_COUNT["full"]]
    assert spares == cands[len(picks):len(picks) + 2]
    picks, _ = recommend.fallback_picks(cands, "half")
    assert len(picks) == recommend.FALLBACK_COUNT["half"]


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


def test_stay_minutes_default_and_clamp():
    row = replace(ROWS[0], stay_min=None, theme="cafe")
    assert recommend.stay_minutes(row, None) == 40
    assert recommend.stay_minutes(replace(row, theme="sight"), None) == 60
    assert recommend.stay_minutes(row, 75) == 75
    assert recommend.stay_minutes(row, 2) == 40      # 말이 안 되는 AI 값은 버림
    assert recommend.stay_minutes(row, 900) == 40


# --- R2a 이미 본 장소(exclude_ids) ---

def test_exclude_ids_are_filtered_out():
    seen = ["pl_fx_01", "pl_fx_02", "pl_fx_10"]
    rows = recommend.filter_places(ROWS, req(exclude_ids=seen), CITY)
    assert not ids(rows) & set(seen)
    assert ids(rows) == ids(recommend.filter_places(ROWS, req(), CITY)) - set(seen)
