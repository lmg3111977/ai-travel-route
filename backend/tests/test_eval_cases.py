"""1차 결정적 평가 10사례(4_설계 심층 조사 "평가", 5_구현계획 S5: 결정적 10사례. 40사례 평가 틀은 R4 `scripts/eval_quality.py`).

조건 10세트를 FakeLLM(PromptFakeLLM)·가짜 구글·fixture 36곳으로 돌려, 사례마다 같은 불변식을 검사한다:
지어낸 장소 0(고른 것 ⊆ 후보), 개수 범위, 테마·예산·휴무 준수, 시간창, 이벤트 순서, rec_log에 구글 값 없음.
마지막으로 조건이 다르면 루트가 달라지는지(사람마다 다른 루트) 본다. 네트워크·DB 없음.
"""
import asyncio
import json
from datetime import timedelta

import pytest

from app import llm, pipeline, recommend, routing
from app.contract import ErrorCode, RouteRequest, jst_today
from app.repo import FIXTURE_PATH, FixtureRepository
from app.status import FakeStatusChecker


def next_weekday(iso: int):
    d = jst_today() + timedelta(days=1)
    while d.isoweekday() != iso:
        d += timedelta(days=1)
    return d


CASES = {
    "full_all_themes_mid": dict(duration="full", themes=["sight", "food", "cafe"], budget="mid", lesser_known="mid"),
    "full_sight_food_high": dict(duration="full", themes=["sight", "food"], budget="high", lesser_known="low"),
    "full_lesser_known_high": dict(duration="full", themes=["sight", "food", "cafe"], budget="high",
                                   lesser_known="high"),
    "half_sight_food": dict(duration="half", themes=["sight", "food"], budget="mid", lesser_known="mid"),
    "half_all_low_budget": dict(duration="half", themes=["sight", "food", "cafe"], budget="low", lesser_known="mid"),
    "full_umeda_start": dict(duration="full", themes=["sight", "food", "cafe"], budget="mid", lesser_known="mid",
                             start_point="umeda"),
    "full_family_morning": dict(duration="full", themes=["sight", "food"], budget="mid", lesser_known="low",
                                companion="family", start_time="08:00"),
    "half_evening_couple": dict(duration="half", themes=["food", "cafe", "sight"], budget="high",
                                lesser_known="mid", companion="couple", start_time="17:00"),
    "full_monday": dict(duration="full", themes=["sight", "food", "cafe"], budget="mid", lesser_known="mid",
                        weekday=1),
    "full_sunday": dict(duration="full", themes=["sight", "food", "cafe"], budget="high", lesser_known="mid",
                        weekday=7),
}


def make_req(case: dict, seed: int = 7) -> RouteRequest:
    c = dict(case)
    weekday = c.pop("weekday", 4)
    base = dict(trip_date=next_weekday(weekday), start_point="namba", companion="solo", seed=seed)
    return RouteRequest(**{**base, **c})


def run(req: RouteRequest):
    repo = FixtureRepository(FIXTURE_PATH)
    svc = pipeline.Services(repo=repo, llm=llm.PromptFakeLLM(), model=llm.MODELS["haiku"],
                            status=FakeStatusChecker(), walker=routing.FakeWalkRouter())

    async def go():
        return [e async for e in pipeline.run_route(req, svc, is_test=True)]
    return asyncio.run(go()), repo


def minutes(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[3:])


@pytest.mark.parametrize("name", list(CASES))
def test_eval_case_invariants(name):
    req = make_req(CASES[name])
    events, repo = run(req)
    types = [e.type for e in events]
    assert types[0] == "accepted" and types[-1] == "done", (name, events[-1])
    assert events[-1].fallback is False  # FakeLLM은 형식이 맞는 응답 → AI 대체 없음

    rec = repo.rec_logs[-1]
    by_id = {p.id: p for p in repo.places("osaka")}
    route = next(e for e in events if e.type == "route")
    order = route.order

    # 지어낸 장소 0
    assert set(rec["picked_ids"]) <= set(rec["candidate_ids"])
    assert set(order) <= set(rec["picked_ids"])
    # 개수: 시간창으로 뺄 수는 있어도 1곳 이상, 상한 이하
    assert 1 <= len(order) <= llm.PICK_RANGE[req.duration][1]
    # 테마·예산·휴무
    for pid in order:
        p = by_id[pid]
        assert p.theme in req.themes
        assert p.price_band is None or p.price_band <= recommend.MAX_BAND[req.budget]
        assert p.closed_days is None or req.trip_date.isoweekday() not in p.closed_days
    # 시간창: 출발 시각 이후, 마지막 도착은 시간창 안
    tl = route.timeline
    assert [t.id for t in tl] == order
    assert minutes(tl[0].arrive) >= minutes(req.start_time)
    assert minutes(tl[-1].arrive) <= minutes(req.start_time) + routing.WINDOW_MIN[req.duration]
    # 소개는 루트의 장소마다 하나
    assert sorted(e.id for e in events if e.type == "intro") == sorted(order)
    # rec_log에 구글 유래 값 없음(4_설계 검토 11번)
    blob = json.dumps(rec["result"])
    for banned in ("lat", "lng", "legs", "timeline", "polyline", "businessStatus"):
        assert f'"{banned}"' not in blob
    assert "turnstile_token" not in rec["conditions"]


def test_eval_cases_different_conditions_give_different_routes():
    routes = {}
    for name, case in CASES.items():
        events, _ = run(make_req(case))
        routes[name] = tuple(next(e for e in events if e.type == "route").order)
    assert len(set(routes.values())) >= 8, routes  # 10세트 중 8가지 이상 서로 다른 루트


def test_eval_same_condition_different_seed_changes_combination():
    case = CASES["full_all_themes_mid"]
    combos = {frozenset(next(e for e in run(make_req(case, seed=s))[0] if e.type == "route").order)
              for s in range(5)}
    assert len(combos) >= 3


def test_eval_impossible_condition_is_not_enough_candidates():
    events, _ = run(make_req(dict(duration="half", start_point="umeda", themes=["cafe"], budget="low",
                                  lesser_known="mid")))
    assert events[-1].type == "error" and events[-1].code == ErrorCode.NOT_ENOUGH_CANDIDATES
