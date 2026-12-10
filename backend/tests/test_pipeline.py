"""S3 실제 파이프라인 시험: FakeLLM·가짜 구글 응답·fixture 저장소. 네트워크·DB 없음."""
import asyncio
import json
import random
from datetime import timedelta
from pathlib import Path

import pytest

from app import llm, note_parser, pipeline, recommend, routing
from app.contract import ErrorCode, RouteRequest, jst_today
from app.repo import FixtureRepository

FIXTURE = Path(__file__).resolve().parent.parent / "app" / "fixtures" / "osaka_places.json"


def thursday():
    d = jst_today() + timedelta(days=1)
    while d.isoweekday() != 4:  # fixture에 목요일 휴무 장소가 없어 후보 수가 요일에 따라 흔들리지 않는다
        d += timedelta(days=1)
    return d


def req(**kw) -> RouteRequest:
    base = dict(trip_date=thursday(), duration="full", start_point="namba", budget="mid", companion="solo",
                themes=["sight", "food", "cafe"], lesser_known="mid", seed=42)
    base.update(kw)
    return RouteRequest(**base)


class ScriptLLM:
    """응답 문자열·함수(프롬프트 → 문자열)·예외를 차례로 돌려주는 시험용 LLM. 호출 수를 센다."""

    def __init__(self, responses, delay_s=0.0):
        self.responses = list(responses)
        self.delay_s = delay_s
        self.calls = 0
        self.last_usage = None

    async def stream(self, model, system, user):
        self.calls += 1
        r = self.responses[min(self.calls, len(self.responses)) - 1]
        if isinstance(r, Exception):
            raise r
        if callable(r):
            r = r(user)
        for i in range(0, len(r), 7):
            if self.delay_s:
                await asyncio.sleep(self.delay_s)
            yield r[i:i + 7]
        self.last_usage = {"input_tokens": 10, "output_tokens": 5}


def prompt_aliases(user):
    return [json.loads(line)["alias"] for line in user.splitlines() if line.startswith('{"alias"')]


def answer(top, intro="조용히 둘러보기 좋은 곳이에요.", extra=()):
    """프롬프트의 후보 전부에 점수(top이면 10, 아니면 0) + top의 소개. extra = 후보 밖 별칭(지어낸 것)."""
    def make(user):
        aliases = prompt_aliases(user)
        scores = [{"alias": a, "score": 10 if a in top else 0} for a in [*aliases, *extra]]
        return json.dumps({"scores": scores, "intros": [{"alias": a, "intro": intro} for a in top]},
                          ensure_ascii=False)
    return make


def services(llm_obj=None, repo=None, walker=None, **settings):
    return pipeline.Services(
        repo=repo or FixtureRepository(FIXTURE),
        llm=llm_obj or llm.PromptFakeLLM(),
        model=llm.MODELS["haiku"],
        walker=walker or routing.FakeWalkRouter(),
        settings=pipeline.Settings(**settings),
        llm_label="fake",
    )


def run(r, svc, **kw):
    async def go():
        return [e async for e in pipeline.run_route(r, svc, **kw)]
    return asyncio.run(go())


def types(events):
    return [e.type for e in events]


def places(events):
    return [e for e in events if e.type == "place"]


def final_ids(events):
    route = next(e for e in events if e.type == "route")
    return route.order


# --- 이벤트 순서 ---

def test_stream_order_with_prompt_fake_llm():
    ev = run(req(), services())
    t = types(ev)
    assert t[0] == "accepted" and t[-1] == "done"
    assert t.index("stage") < t.index("place")
    stages = [e.name for e in ev if e.type == "stage"]
    assert stages == ["filtering", "selecting", "routing", "writing"]  # D-068: checking 없음
    first_place, route_i = t.index("place"), t.index("route")
    assert first_place < t.index("route") < t.index("intro")
    assert all(x in ("place", "stage") for x in t[first_place:route_i])  # 시간창으로 빼지 않는다(D-071 ⑩)
    assert t.count("intro") == len(final_ids(ev))
    assert ev[-1].rec_id == ev[0].rec_id and ev[-1].fallback is False


def test_recorded_sample_fixture_runs_without_fallback():
    repo = FixtureRepository(FIXTURE)
    ev = run(req(), services(llm.FakeLLM([llm.SAMPLE_FIXTURE]), repo=repo))
    assert len(repo.rec_logs[-1]["candidate_ids"]) == 20  # 녹화 예시는 별칭 20개
    assert ev[-1].type == "done" and ev[-1].fallback is False
    assert 5 <= len(places(ev)) <= 7


def test_pins_come_all_at_once_when_scores_close_and_route_matches():
    """P1: 점수 배열이 닫히면 루트를 정하고 핀을 한꺼번에 보낸다. rec_log에 점수를 남기고 picked = order."""
    repo = FixtureRepository(FIXTURE)
    ev = run(req(), services(repo=repo))
    t = types(ev)
    first = t.index("place")
    n = len(places(ev))
    assert t[first:first + n] == ["place"] * n and 5 <= n <= 7
    rec = repo.rec_logs[-1]
    assert rec["picked_ids"] == rec["result"]["order"] == final_ids(ev) == [p.id for p in places(ev)]
    assert set(rec["result"]["scores"]) == set(rec["candidate_ids"])
    assert rec["prompt_version"] == llm.PROMPT_VERSION


# --- 검증기: 지어낸 ID ---

def test_fabricated_alias_is_never_sent_and_counted():
    repo = FixtureRepository(FIXTURE)
    # 후보 15곳만 남는 조건이면 c16~c20은 지어낸 별칭
    r = req(duration="half", budget="low", lesser_known="low")  # 후보 17곳
    cands = recommend.select_candidates(
        recommend.filter_places(repo.places("osaka"), r, repo.cities()[0].start_points["namba"]), r, random.Random(42))
    n = len(cands)
    assert n < 20, "이 시험은 후보가 20곳 미만인 조건이 필요하다"
    fake = f"c{n + 1:02d}"
    script = ScriptLLM([answer(["c01", "c02", "c03"], extra=[fake])] * 2)
    ev = run(r, services(script, repo=repo))
    sent = {e.id for e in places(ev)}
    assert sent <= set(repo.rec_logs[-1]["candidate_ids"])
    assert repo.rec_logs[-1]["meta"]["invalid_aliases"] >= 1


# --- 조건 준수(고른 테마 ⊆ 요청 테마, 예산 100%) ---

@pytest.mark.parametrize("seed", range(8))
@pytest.mark.parametrize("themes, budget", [(["food"], "low"), (["sight", "cafe"], "mid"),
                                            (["sight", "food", "cafe"], "high"), (["cafe"], "mid")])
def test_condition_compliance(seed, themes, budget):
    repo = FixtureRepository(FIXTURE)
    by_id = {p.id: p for p in repo.places("osaka")}
    ev = run(req(themes=themes, budget=budget, seed=seed, duration="full"), services(repo=repo))
    if ev[-1].type == "error":
        assert ev[-1].code == ErrorCode.NOT_ENOUGH_CANDIDATES
        return
    for p in places(ev):
        assert p.theme in themes
        band = by_id[p.id].price_band
        assert band is None or band <= recommend.MAX_BAND[budget]
        assert p.price_band == band


# --- 1회 재시도 후 AI 없는 대체 ---

def test_retry_once_then_fallback_to_allocation_order():
    repo = FixtureRepository(FIXTURE)
    bad = ScriptLLM(['{"scores": [{"alias": "c01", "score": 5}], "intros": []}'])  # 점수 빠짐
    ev = run(req(), services(bad, repo=repo))
    assert bad.calls == 2
    assert ev[-1].type == "done" and ev[-1].fallback is True
    rec = repo.rec_logs[-1]
    assert rec["fallback_reason"] == "invalid_output"
    # 대체 = 후보 순서로 매긴 점수(앞일수록 높음)로 같은 탐색
    by_id = {r.id: r for r in repo.places("osaka")}
    cands = [by_id[i] for i in rec["candidate_ids"]]
    start = _start_of(repo, rec)
    choices = routing.choice_table({"start": (start["lat"], start["lng"])} | {r.id: (r.lat, r.lng) for r in cands},
                                   repo.stations("osaka"))
    assert rec["picked_ids"] == pipeline.route_for(cands, pipeline.rank_scores(cands), choices, (5, 7)).order
    intros = [e for e in ev if e.type == "intro"]
    assert intros and all(i.basis == "template" for i in intros)


def test_second_attempt_success_is_not_fallback():
    good = answer(["c01", "c02", "c03", "c04", "c05"])
    script = ScriptLLM(['{"scores": [', good])
    ev = run(req(), services(script))
    assert script.calls == 2 and ev[-1].fallback is False


def test_llm_exception_falls_back():
    repo = FixtureRepository(FIXTURE)
    ev = run(req(), services(ScriptLLM([RuntimeError("boom")]), repo=repo))
    assert ev[-1].type == "done" and ev[-1].fallback is True
    assert repo.rec_logs[-1]["fallback_reason"] == "llm_error"


def test_route_kept_when_intros_are_cut_off():
    """점수가 다 들어와 루트를 정한 뒤 소개가 끊기면 대체가 아니다: 핀·루트는 그대로, 받은 소개만 AI."""
    full = answer(["c01", "c02", "c03", "c04", "c05"])
    script = ScriptLLM([lambda user: full(user)[:-40]])  # 소개 배열 중간에서 끊김
    repo = FixtureRepository(FIXTURE)
    ev = run(req(), services(script, repo=repo))
    sent = [e.id for e in places(ev)]
    assert ev[-1].type == "done" and ev[-1].fallback is False and script.calls == 1
    assert len(sent) == len(set(sent)) and 5 <= len(sent) <= 7
    assert repo.rec_logs[-1]["fallback_reason"] is None


# --- 시간 제한 ---

def test_claude_over_timeout_gives_ai_less_result():
    repo = FixtureRepository(FIXTURE)
    slow = ScriptLLM([answer(["c01", "c02", "c03", "c04", "c05"])], delay_s=0.05)
    ev = run(req(), services(slow, repo=repo, llm_timeout_s=0.1))
    assert ev[-1].type == "done" and ev[-1].fallback is True
    assert repo.rec_logs[-1]["fallback_reason"] == "llm_timeout"


def test_timeout_while_writing_intros_keeps_ai_route():
    class ScoresThenHang:
        last_usage = None

        async def stream(self, model, system, user):
            text = answer(["c01", "c02", "c03", "c04", "c05"])(user)
            cut = text.index('"intros"')
            yield text[:cut]
            await asyncio.sleep(5)
            yield text[cut:]
    repo = FixtureRepository(FIXTURE)
    ev = run(req(seed=3), services(ScoresThenHang(), repo=repo, llm_timeout_s=1.0))  # seed 3: c01~c05가 한 루트에 다 들어감 · 탐색(스레드)이 끝날 여유, 멈춤은 5초
    rec = repo.rec_logs[-1]
    assert ev[-1].type == "done" and ev[-1].fallback is False
    assert rec["fallback_reason"] is None and rec["meta"]["retry_reason"] == "llm_timeout"
    assert set(rec["picked_ids"]) == set(rec["candidate_ids"][:5])  # 점수 10인 c01~c05
    assert all(e.basis == "template" for e in ev if e.type == "intro")


def test_server_deadline_gives_upstream_timeout():
    repo = FixtureRepository(FIXTURE)
    hang = ScriptLLM([answer(["c01", "c02", "c03", "c04", "c05"])], delay_s=5)
    ev = run(req(), services(hang, repo=repo, deadline_s=0.3, llm_timeout_s=10))
    assert ev[-1].type == "error" and ev[-1].code == ErrorCode.UPSTREAM_TIMEOUT
    assert repo.rec_logs[-1]["status"] == "error"


def test_default_time_limits_match_design():
    s = pipeline.Settings()
    assert (s.deadline_s, s.llm_timeout_s) == (50, 30)


# --- 영업 확인 없음(D-068) ---

def test_recommendation_makes_no_places_calls_and_keeps_picks():
    """D-068: 추천은 businessStatus를 부르지 않는다 → 고른 곳이 그대로 남고 구글 호출은 Routes 도보뿐."""
    class RealWalk(routing.FakeWalkRouter):
        real_calls = True
    repo = FixtureRepository(FIXTURE)
    script = ScriptLLM([answer(["c01", "c02", "c03", "c04", "c05"])])
    ev = run(req(seed=3), services(script, repo=repo, walker=RealWalk()))  # seed 3: c01~c05가 한 루트에 다 들어감
    rec = repo.rec_logs[-1]
    assert not [e for e in ev if e.type == "place_removed"]
    assert set(final_ids(ev)) == set(rec["candidate_ids"][:5])
    assert rec["google_calls"] == rec["meta"]["walk_calls"]  # Places 0
    assert "status_failures" not in rec["meta"]


# --- 고정 오류 코드 ---

def test_not_enough_candidates_error():
    ev = run(req(duration="half", start_point="umeda", themes=["cafe"], budget="low"), services())
    assert types(ev)[-1] == "error" and ev[-1].code == ErrorCode.NOT_ENOUGH_CANDIDATES


def test_repo_failure_is_internal_error():
    class BrokenRepo(FixtureRepository):
        def places(self, city):
            raise RuntimeError("db down")
    ev = run(req(), services(repo=BrokenRepo(FIXTURE)))
    assert ev[-1].type == "error" and ev[-1].code == ErrorCode.INTERNAL
    assert "db down" not in ev[-1].hint


# --- 소개 출처(intro 4번)·rec_log(A-7) ---

def test_intro_basis_and_attribution():
    repo = FixtureRepository(FIXTURE)
    by_id = {p.id: p for p in repo.places("osaka")}
    ev = run(req(), services(repo=repo))
    for i in (e for e in ev if e.type == "intro"):
        row = by_id[i.id]
        if i.basis == "wikivoyage":
            assert row.excerpt and i.attribution.url == row.source_url and i.attribution.modified
        else:
            assert i.attribution is None and i.text == recommend.template_intro(row)


def test_rec_log_fields_and_no_google_values():
    repo = FixtureRepository(FIXTURE)
    ev = run(req(), services(repo=repo), is_test=True)
    rec = repo.rec_logs[-1]
    assert rec["id"] == ev[0].rec_id and rec["status"] == "done" and rec["is_test"] is True
    assert isinstance(rec["first_place_ms"], int) and rec["first_place_ms"] <= rec["latency_ms"]
    assert rec["fallback_reason"] is None and rec["seed"] == 42
    assert rec["model"] == "fake" and rec["prompt_version"] == llm.PROMPT_VERSION
    assert len(rec["candidate_ids"]) == 20
    assert rec["result"]["order"] == final_ids(ev)
    blob = json.dumps(rec["result"])
    for banned in ("lat", "lng", "legs", "timeline", "polyline", "businessStatus"):
        assert f'"{banned}"' not in blob  # 키 이름으로 검사("template" 안의 lat 제외)


def test_seed_is_generated_when_missing():
    repo = FixtureRepository(FIXTURE)
    run(req(seed=None), services(repo=repo))
    assert isinstance(repo.rec_logs[-1]["seed"], int)


def test_lesser_known_high_records_community_pick_ratio():
    repo = FixtureRepository(FIXTURE)
    # seed 3은 최종 순서에 커뮤니티 픽과 아닌 곳이 섞여 나온다(분모·분자가 틀리면 값이 달라짐)
    run(req(lesser_known="high", seed=3), services(repo=repo))
    rec = repo.rec_logs[-1]
    ratio = rec["meta"]["community_pick_ratio"]
    by_id = {r.id: r for r in repo.places("osaka")}
    order = rec["result"]["order"]
    expected = sum(by_id[pid].is_community_pick for pid in order) / len(order)
    assert 0 < expected < 1
    assert ratio == pytest.approx(expected)


# --- 1회차 리뷰 반영 ---

def test_fallback_uses_template_intro_even_when_failed_attempts_had_intros():
    script = ScriptLLM([answer(["c01", "c02", "c03", "c04", "c05"], extra=["c99"])] * 2)  # 지어낸 별칭 → 무효
    ev = run(req(), services(script))
    assert ev[-1].fallback is True
    assert all(e.basis == "template" for e in ev if e.type == "intro")


def test_meta_records_error_code_and_llm_error_type():
    repo = FixtureRepository(FIXTURE)
    run(req(), services(ScriptLLM([ValueError("x")]), repo=repo))
    assert repo.rec_logs[-1]["meta"]["llm_error"] == "ValueError"
    run(req(duration="half", start_point="umeda", themes=["cafe"], budget="low"), services(repo=repo))
    assert repo.rec_logs[-1]["meta"]["error_code"] == "NOT_ENOUGH_CANDIDATES"


def test_fabricated_alias_in_scores_is_counted():
    repo = FixtureRepository(FIXTURE)
    r = req(duration="half", budget="low", lesser_known="low")  # 후보 17곳 → c20은 지어낸 별칭
    script = ScriptLLM([answer(["c01", "c02", "c03"], extra=["c20"])] * 2)
    run(r, services(script, repo=repo))
    assert repo.rec_logs[-1]["meta"]["invalid_aliases"] >= 1


def test_retry_success_records_first_failure():
    repo = FixtureRepository(FIXTURE)
    good = answer(["c01", "c02", "c03", "c04", "c05"])
    run(req(), services(ScriptLLM(['{"scores": [', good]), repo=repo))
    assert repo.rec_logs[-1]["meta"]["retry_reason"] == "invalid_output"


# --- S4: 동선(구글 도보·전철 추정)·휴무 ---

@pytest.mark.parametrize("offset", range(7))
def test_no_closed_day_violation_on_any_weekday(offset):
    repo = FixtureRepository(FIXTURE)
    by_id = {p.id: p for p in repo.places("osaka")}
    day = jst_today() + timedelta(days=1 + offset)
    ev = run(req(trip_date=day), services(repo=repo))
    assert ev[-1].type == "done"
    for pid in final_ids(ev):
        days = by_id[pid].closed_days
        assert days is None or day.isoweekday() not in days


def test_route_legs_walk_with_polyline_or_transit_estimate_with_link():
    ev = run(req(), services())
    route = next(e for e in ev if e.type == "route")
    assert route.legs and len(route.legs) == len(route.order)
    for leg in route.legs:
        if leg.mode == "walk":
            assert leg.polyline and not leg.estimated  # 가짜 Routes가 성공
        else:
            assert leg.estimated and leg.maps_url and "travelmode=transit" in leg.maps_url and leg.polyline is None


def test_half_day_keeps_three_to_four_places_without_time_removal():
    """D-071 ⑤⑩: 반나절은 3~4곳, 체류가 길어도 시간창으로 빼지 않는다(place_removed 없음)."""
    ev = run(req(duration="half"), services(ScriptLLM([answer(["c01", "c02", "c03", "c04"])])))
    assert ev[-1].type == "done" and not [e for e in ev if e.type == "place_removed"]
    assert 3 <= len(final_ids(ev)) <= 4


def test_walk_calls_count_only_real_router():
    class RealLikeWalker(routing.FakeWalkRouter):
        real_calls = True
    repo = FixtureRepository(FIXTURE)
    ev = run(req(), services(repo=repo, walker=RealLikeWalker()))
    route = next(e for e in ev if e.type == "route")
    walks = sum(1 for leg in route.legs if leg.mode == "walk")
    assert repo.rec_logs[-1]["google_calls"] == walks  # 가짜 businessStatus는 0, 도보 호출만
    assert repo.rec_logs[-1]["meta"]["walk_calls"] == walks


def test_walk_failure_falls_back_and_still_done():
    class DownWalker:
        real_calls = False

        async def walk(self, a, b):
            raise RuntimeError("routes down")
    repo = FixtureRepository(FIXTURE)
    ev = run(req(), services(repo=repo, walker=DownWalker()))
    assert ev[-1].type == "done"
    route = next(e for e in ev if e.type == "route")
    assert all(leg.estimated and leg.polyline is None for leg in route.legs)
    assert repo.rec_logs[-1]["meta"]["walk_failures"] == sum(1 for leg in route.legs if leg.mode == "walk")


def test_cut_off_llm_attempt_marks_tokens_partial():
    """30초 시간 초과로 끊긴 시도는 과금 토큰을 다 못 셌다는 표시를 rec_log에 남긴다(1차 독립 검토)."""
    repo = FixtureRepository(FIXTURE)
    slow = ScriptLLM([answer(["c01", "c02", "c03", "c04", "c05"])], delay_s=0.05)
    run(req(), services(slow, repo=repo, llm_timeout_s=0.1))
    assert repo.rec_logs[-1]["meta"]["tokens_partial"] is True


def test_finished_llm_attempt_tokens_are_complete():
    repo = FixtureRepository(FIXTURE)
    ok = ScriptLLM([answer(["c01", "c02", "c03", "c04", "c05"])])
    run(req(), services(ok, repo=repo))
    rec = repo.rec_logs[-1]
    assert rec["meta"]["tokens_partial"] is False and rec["tokens"]["input_tokens"] == 10


def test_walk_calls_are_recorded_before_routes_requests_go_out():
    """Routes 호출이 나간 뒤 요청이 끊겨도 정산에서 0으로 빠지지 않게, 호출 수를 호출 전에 기록한다."""
    class HangingRealWalker:
        real_calls = True

        async def walk(self, a, b):
            await asyncio.sleep(10)

    repo = FixtureRepository(FIXTURE)
    ev = run(req(), services(repo=repo, walker=HangingRealWalker(), deadline_s=0.5))
    assert ev[-1].type == "error" and ev[-1].code == ErrorCode.UPSTREAM_TIMEOUT
    rec = repo.rec_logs[-1]
    assert rec["meta"]["walk_calls"] > 0
    assert rec["google_calls"] >= rec["meta"]["walk_calls"]


def test_routing_plan_reports_walk_calls_before_calling():
    seen = []

    class Walker:
        async def walk(self, a, b):
            seen.append(("walk", list(reported)))
            return routing.WalkResult(minutes=5, meters=300, polyline="abc")

    reported = []
    rows = FixtureRepository(FIXTURE).places("osaka")[:3]
    plan = asyncio.run(routing.plan({"lat": rows[0].lat, "lng": rows[0].lng}, rows,
                                    Walker(), on_walk_calls=reported.append))
    assert reported == [plan.walk_calls]
    assert all(r == [plan.walk_calls] for _, r in seen)  # 첫 호출보다 먼저 알렸다


# --- R2a 다시 추천(exclude_ids) ---

def test_exclude_ids_never_reach_candidates_or_result():
    first = services()
    run(req(), first)
    seen = first.repo.rec_logs[-1]["picked_ids"] + first.repo.rec_logs[-1]["candidate_ids"][:6]
    svc = services()
    events = run(req(exclude_ids=seen), svc)
    assert types(events)[-1] == "done"
    rec = svc.repo.rec_logs[-1]
    assert not set(rec["candidate_ids"]) & set(seen)
    assert not {p.id for p in places(events)} & set(seen)
    # 본 장소 목록은 rec_log에 남기지 않는다(D-018) — 개수만
    assert "exclude_ids" not in rec["conditions"] and rec["meta"]["exclude_count"] == len(set(seen))


def test_exclude_leaving_under_12_candidates_is_not_enough_with_reset_hint():
    pool = [r.id for r in FixtureRepository(FIXTURE).places("osaka") if r.theme in ("sight", "food")]
    svc = services()
    events = run(req(themes=["sight", "food"], exclude_ids=pool[:20]), svc)
    err = events[-1]
    assert err.type == "error" and err.code == "NOT_ENOUGH_CANDIDATES"
    assert "본 장소" in err.hint


def test_not_enough_without_exclusion_effect_keeps_relax_hint():
    svc = services()
    events = run(req(duration="half", start_point="umeda", themes=["cafe"], budget="low", exclude_ids=["pl_fx_01"]), svc)
    assert events[-1].code == "NOT_ENOUGH_CANDIDATES" and "본 장소" not in events[-1].hint


def test_routing_gets_station_data_from_repo(monkeypatch):
    """R5: 파이프라인은 저장소의 역 목록을 순서·구간 계산에 넘긴다(fixture 저장소 = 역 fixture)."""
    seen = {}
    real = routing.plan

    async def spy(*a, **k):
        seen["stations"] = k.get("stations")
        return await real(*a, **k)

    monkeypatch.setattr(routing, "plan", spy)
    repo = FixtureRepository(FIXTURE)
    ev = run(req(), services(repo=repo))
    assert types(ev)[-1] == "done"
    assert seen["stations"] == repo.stations("osaka") and seen["stations"]


# --- P2 이동 범위·걷기 적게·완화 ---

def _legs(ev):
    return next(e for e in ev if e.type == "route").legs


def _start_of(repo, rec):
    """P4: 추천 때 고른 출발점(limits.start_point)의 좌표."""
    return recommend.start_point(rec["result"]["limits"]["start_point"], repo.cities()[0]).point


def _est(repo, rec, r):
    """고른 순서의 구간 추정(구글 도보로 바꾸기 전 값) — 상한 검사용."""
    by_id = {p.id: p for p in repo.places("osaka")}
    start = _start_of(repo, rec)
    order = rec["result"]["order"]
    pts = {"start": (start["lat"], start["lng"])} | {i: (by_id[i].lat, by_id[i].lng) for i in order}
    ch = routing.choice_table(pts, repo.stations("osaka"), *routing.walking(r.less_walking))
    seq = ["start", *order]
    return [ch[(a, b)] for a, b in zip(seq, seq[1:])]


@pytest.mark.parametrize("kw", [dict(seed=1), dict(seed=7, duration="half"), dict(seed=3, themes=["food", "cafe"]),
                                dict(seed=9, start_point="umeda")])
def test_request_without_p2_fields_is_same_as_before_p2(monkeypatch, kw):
    """성공 기준 ①: 새 필드 없는 요청 = 시내 곳곳·걷기 적게 끔 = P2 전(상한 없음·반경·λ·걷기 가중치 그대로)."""
    repo = FixtureRepository(FIXTURE)
    ev = run(req(**kw), services(repo=repo))
    assert ev[-1].type == "done" and ev[-1].relaxed == []
    rec = repo.rec_logs[-1]
    assert rec["conditions"]["range"] == "city" and rec["conditions"]["less_walking"] is False
    assert rec["result"]["limits"] == {"radius_m": recommend.RADIUS_M[req(**kw).duration],
                                       "leg_cap": recommend.RANGES["city"].leg_cap, "relaxed": [],
                                       "start_point": rec["result"]["limits"]["start_point"]}
    monkeypatch.setitem(recommend.RANGES, "city", recommend.Range(recommend.RADIUS_M, 10**6, 0.2))  # 상한 없음
    before_repo = FixtureRepository(FIXTURE)
    before = run(req(**kw), services(repo=before_repo))
    assert before_repo.rec_logs[-1]["picked_ids"] == rec["picked_ids"]
    assert [lg.model_dump() for lg in _legs(before)] == [lg.model_dump() for lg in _legs(ev)]


@pytest.mark.parametrize("rng", ["near", "city", "far"])
@pytest.mark.parametrize("less", [False, True])
def test_each_range_keeps_leg_cap_and_place_count_without_relaxing(rng, less):
    """성공 기준 ②④: 완화가 없으면 구간 상한 위반 0·방문 수 범위 안·반경 안, 걷기 적게면 도보 상한 넘는 도보 구간 0."""
    repo = FixtureRepository(FIXTURE)
    for seed in (1, 2, 3):
        r = req(seed=seed, range=rng, less_walking=less)
        ev = run(r, services(repo=repo))
        assert ev[-1].type == "done", ev[-1]
        rec = repo.rec_logs[-1]
        est = _est(repo, rec, r)
        lo, hi = llm.PICK_RANGE[r.duration]
        if not ev[-1].relaxed:
            assert all(c.minutes <= recommend.RANGES[rng].leg_cap for c in est)
            assert lo <= len(rec["result"]["order"]) <= hi
            radius = recommend.radius_of(r)
            start = _start_of(repo, rec)
            by_id = {p.id: p for p in repo.places("osaka")}
            assert radius is None or all(recommend.distance_m(start, (by_id[i].lat, by_id[i].lng)) <= radius
                                         for i in rec["result"]["order"])
        cap = rec["result"]["limits"]["leg_cap"]
        assert all(c.minutes <= cap for c in est)  # 완화했어도 늘린 상한은 지킨다
        if less:
            assert not [c for c in est if c.mode == "walk" and c.minutes > routing.LESS_WALK_CAP]
            walks = [lg for lg in _legs(ev) if lg.mode == "walk"]
            assert all(lg.estimated is False for lg in walks)  # 도보 구간은 구글 도보로 바뀜(가짜)


def test_too_few_nearby_candidates_widens_radius_and_says_so(monkeypatch):
    monkeypatch.setitem(recommend.RANGES, "near", recommend.Range({"half": 300, "full": 300}, 15, 0.3))
    repo = FixtureRepository(FIXTURE)
    ev = run(req(range="near"), services(repo=repo))
    assert ev[-1].type == "done" and ev[-1].relaxed[0] == "radius"
    assert repo.rec_logs[-1]["result"]["limits"]["radius_m"] == recommend.RADIUS_M["full"]


def test_tight_leg_cap_is_relaxed_then_place_count(monkeypatch):
    repo = FixtureRepository(FIXTURE)
    # 상한 6분 → 9분으로 늘려도 5곳 묶음이 없고, 장소 수를 줄여 3곳 이상
    monkeypatch.setitem(recommend.RANGES, "near", recommend.Range({"half": 1500, "full": 2000}, 6, 0.3))
    ev = run(req(range="near", seed=1), services(repo=repo))
    assert ev[-1].type == "done"
    rec = repo.rec_logs[-1]
    assert "leg_cap" in ev[-1].relaxed and rec["result"]["limits"]["leg_cap"] == 6 * recommend.LEG_CAP_RELAX
    n = len(rec["result"]["order"])
    assert recommend.MIN_PLACES <= n and (("count" in ev[-1].relaxed) == (n < llm.PICK_RANGE["full"][0]))
    assert ev[-1].relaxed == [x for x in ("radius", "leg_cap", "count") if x in ev[-1].relaxed]  # 푼 순서


def test_no_route_even_after_relaxing_is_not_enough_before_calling_claude(monkeypatch):
    monkeypatch.setitem(recommend.RANGES, "near", recommend.Range({"half": 1500, "full": 2000}, 0, 0.3))
    script = ScriptLLM([answer(["c01"])])
    ev = run(req(range="near"), services(script))
    assert ev[-1].type == "error" and ev[-1].code == ErrorCode.NOT_ENOUGH_CANDIDATES
    assert script.calls == 0


def test_route_for_relaxes_in_order():
    repo = FixtureRepository(FIXTURE)
    cands = recommend.filter_places(repo.places("osaka"), req(), repo.cities()[0].start_points["namba"])[:20]
    start = repo.cities()[0].start_points["namba"]
    choices = routing.choice_table({"start": (start["lat"], start["lng"])} | {r.id: (r.lat, r.lng) for r in cands},
                                   repo.stations("osaka"))
    scores = pipeline.rank_scores(cands)
    wide = pipeline.route_for(cands, scores, choices, (5, 7), recommend.Range(None, 10**6, 0.2))
    assert wide.relaxed == [] and 5 <= len(wide.order) <= 7
    with pytest.raises(recommend.NotEnoughCandidates):
        pipeline.route_for(cands, scores, choices, (5, 7), recommend.Range(None, 0, 0.2))


# --- P4 출발점 자동 선택·문장 출발지·꼭 갈 곳(D-065) ---

def _route(ev):
    return next(e for e in ev if e.type == "route")


def _weekday(n):
    d = jst_today() + timedelta(days=1)
    while d.isoweekday() != n:
        d += timedelta(days=1)
    return d


def test_auto_start_is_a_city_start_point_sent_in_route_and_deterministic():
    repo = FixtureRepository(FIXTURE)
    ev = run(req(), services(repo=repo))
    rec = repo.rec_logs[-1]
    code = rec["result"]["limits"]["start_point"]
    p = repo.cities()[0].start_points[code]
    s = _route(ev).start
    assert (s.code, s.lat, s.lng) == (code, p["lat"], p["lng"]) and s.name_ko in ("난바", "우메다")
    assert rec["meta"]["start_source"] == "auto"
    assert _route(run(req(), services())).start == s  # 같은 조건 → 같은 출발점


def test_auto_start_follows_must_visit_places():
    """꼭 갈 곳이 모두 북쪽(우메다 둘레)이면 우메다에서 출발한다."""
    repo = FixtureRepository(FIXTURE)
    ev = run(req(must_visit=["pl_fx_06", "pl_fx_17", "pl_fx_25"]), services(repo=repo))
    assert _route(ev).start.code == "umeda" and repo.rec_logs[-1]["result"]["limits"]["start_point"] == "umeda"


@pytest.mark.parametrize("note, code, source, rng", [
    ("우메다역에서 출발", "umeda", "note_start", "city"),
    ("숙소가 신사이바시라 그 근처 위주로", "shinsaibashi", "note_lodging", "near"),
])
def test_note_start_and_lodging_set_start_point(note, code, source, rng):
    repo = FixtureRepository(FIXTURE)
    ev = run(req(note=note), services(repo=repo))
    assert ev[-1].type == "done"
    rec = repo.rec_logs[-1]
    s = _route(ev).start
    assert s.code == code and (s.lat, s.lng) == note_parser.AREA_COORDS[code]
    assert rec["result"]["limits"]["start_point"] == code and rec["meta"]["start_source"] == source
    assert rec["result"]["limits"].get("range", rec["conditions"]["range"]) == rng


MUST_SETS = [["pl_fx_01"], ["pl_fx_06", "pl_fx_35"], ["pl_fx_12", "pl_fx_35", "pl_fx_42"]]


@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("must", MUST_SETS)
@pytest.mark.parametrize("kw", [dict(), dict(duration="half", range="near", themes=["cafe", "food"], budget="mid")])
def test_must_visit_is_always_in_route_regardless_of_filters(seed, must, kw):
    """요청한 꼭 갈 곳은 테마·예산·반경·이미 본 곳과 상관없이 100% 루트에 들어간다."""
    repo = FixtureRepository(FIXTURE)
    ev = run(req(seed=seed, must_visit=must, exclude_ids=must[:1], **kw), services(repo=repo))
    assert ev[-1].type == "done", ev[-1]
    assert set(must) <= set(_route(ev).order)
    assert ev[-1].must_visit_closed == [] and ev[-1].must_visit_unmatched == []
    meta = repo.rec_logs[-1]["meta"]["must_visit"]
    assert meta["requested"] == meta["used"] == len(must) and meta["unmatched"] == 0


def test_closed_must_visit_is_kept_and_announced():
    repo = FixtureRepository(FIXTURE)
    ev = run(req(trip_date=_weekday(1), must_visit=["pl_fx_07"]), services(repo=repo))  # 덴노지 공원: 월요일 휴무
    assert "pl_fx_07" in _route(ev).order
    assert [c.model_dump() for c in ev[-1].must_visit_closed] == [
        {"id": "pl_fx_07", "name_ko": "덴노지 공원", "weekday": 1}]
    assert repo.rec_logs[-1]["meta"]["must_visit"]["closed"] == 1


def test_note_must_visit_name_is_included_and_unknown_ones_are_announced():
    repo = FixtureRepository(FIXTURE)
    ev = run(req(note="오사카성은 꼭 가고 싶어요"), services(repo=repo))
    assert "pl_fx_01" in _route(ev).order and ev[-1].must_visit_unmatched == []
    repo = FixtureRepository(FIXTURE)
    ev = run(req(note="엉터리상점은 꼭 가고 싶어요", must_visit=["pl_nope"]), services(repo=repo))
    assert ev[-1].type == "done" and ev[-1].must_visit_unmatched == ["pl_nope", "엉터리상점"]
    meta = repo.rec_logs[-1]["meta"]["must_visit"]
    assert meta["matched"] == 0 and meta["unmatched"] == 2
    assert "엉터리상점" not in json.dumps(repo.rec_logs[-1]["meta"], ensure_ascii=False)  # 이름은 남기지 않음


def test_must_visit_beyond_every_cap_drops_the_cap_and_says_so(monkeypatch):
    """상한·방문 수를 풀어도 꼭 갈 곳을 넣은 루트가 없으면 상한 없이 찾고 relaxed에 leg_cap을 남긴다."""
    monkeypatch.setitem(recommend.RANGES, "near", recommend.Range({"half": 1500, "full": 2000}, 0, 0.3))
    repo = FixtureRepository(FIXTURE)
    ev = run(req(range="near", must_visit=["pl_fx_12"]), services(repo=repo))
    assert ev[-1].type == "done" and "leg_cap" in ev[-1].relaxed
    assert "pl_fx_12" in _route(ev).order and repo.rec_logs[-1]["result"]["limits"]["leg_cap"] is None


def test_must_visit_is_deduped_and_capped_at_three():
    assert req(must_visit=["pl_fx_01", "pl_fx_01", "pl_fx_02"]).must_visit == ["pl_fx_01", "pl_fx_02"]
    with pytest.raises(ValueError):
        req(must_visit=["pl_fx_01", "pl_fx_02", "pl_fx_03", "pl_fx_04"])


def test_routable_requires_a_capped_route_with_must_places():
    repo = FixtureRepository(FIXTURE)
    cands = recommend.filter_places(repo.places("osaka"), req(), repo.cities()[0].start_points["namba"])[:20]
    start = repo.cities()[0].start_points["namba"]
    choices = routing.choice_table({"start": (start["lat"], start["lng"])} | {r.id: (r.lat, r.lng) for r in cands},
                                   repo.stations("osaka"))
    far = max(cands, key=lambda r: recommend.distance_m(start, (r.lat, r.lng))).id
    assert pipeline.routable(cands, choices, recommend.Range(None, 10**6, 0.2), [far])
    assert not pipeline.routable(cands, choices, recommend.Range(None, 0, 0.2), [far])
    routed = pipeline.route_for(cands, pipeline.rank_scores(cands), choices, (5, 7), recommend.Range(None, 0, 0.2),
                                must_ids=[far])
    assert far in routed.order and routed.leg_cap is None and routed.relaxed[0] == "leg_cap"


def test_rec_log_keeps_no_must_visit_ids():
    repo = FixtureRepository(FIXTURE)
    run(req(must_visit=["pl_fx_01", "pl_fx_12"]), services(repo=repo))
    rec = repo.rec_logs[-1]
    assert "must_visit" not in rec["conditions"] and "pl_fx_12" not in json.dumps(rec["meta"])


# --- 같은 테마 연속 완화(route_for) ---

def test_route_for_spreads_same_theme_without_changing_place_count():
    """카페 a·b, 맛집 c·d: 가장 짧은 순서(a b c d)는 같은 테마가 두 번 붙고, 섞은 순서(a c b d)는 이동이 0.6분 더 든다.
    route_for는 장소 수(4곳)를 그대로 두고 섞은 순서를 고른다(벌점 2회 × 이동 1분 상당 > 0.6분)."""
    from dataclasses import replace as dc_replace

    from app import search
    base = FixtureRepository(FIXTURE).places("osaka")[0]
    rows = [dc_replace(base, id=i, name_ko=i, theme=t) for i, t in zip("abcd", ["cafe", "cafe", "food", "food"])]
    near = {("start", "a"): 1, ("a", "b"): 1, ("b", "c"): 1, ("c", "d"): 1, ("a", "c"): 1.2, ("c", "b"): 1.2,
            ("b", "d"): 1.2}
    choices = {(x, y): routing.LegChoice("walk", 2, near.get((x, y), 3.0))
               for x in ["start", *"abcd"] for y in "abcd" if x != y}
    table = {r.id: {r.theme: 8.0} for r in rows}
    _, plain = search.best_route(list("abcd"), table, routing.cost_table(choices), k_range=(4, 4))
    got = pipeline.route_for(rows, dict.fromkeys("abcd", 8.0), choices, (4, 4))
    assert plain == list("abcd") and search.same_theme_pairs(plain, table) == 2
    assert got.order == list("acbd") and search.same_theme_pairs(got.order, table) == 0
    # 테마가 하나뿐이면 벌점을 쓰지 않는다
    one = [dc_replace(r, theme="cafe") for r in rows]
    assert pipeline.route_for(one, dict.fromkeys("abcd", 8.0), choices, (4, 4)).order == list("abcd")


def test_must_visit_with_excerpt_gets_ai_intro_even_after_the_top_intros():
    # 꼭 갈 곳(발췌 있음)은 점수 상위 소개 수에 밀려도 AI 소개를 받는다(소개 수 밖, ps-5)
    must = "pl_fx_35"  # 스미요시 대사(발췌 있음)
    seen = {}

    def make(user):
        rows = [json.loads(line) for line in user.splitlines() if line.startswith('{"alias"')]
        seen["must"] = [r["alias"] for r in rows if r.get("must_visit")]
        others = [r["alias"] for r in rows if not r.get("must_visit")][:llm.INTRO_COUNT]
        scores = [{"alias": r["alias"], "score": 10 if r["alias"] in others else 0} for r in rows]
        intros = [{"alias": a, "intro": "조용히 둘러보기 좋은 곳이에요."} for a in [*others, *seen["must"]]]
        return json.dumps({"scores": scores, "intros": intros}, ensure_ascii=False)

    ev = run(req(must_visit=[must]), services(ScriptLLM([make])))
    assert len(seen["must"]) == 1
    intro = next(e for e in ev if e.type == "intro" and e.id == must)
    assert intro.basis == "wikivoyage"


def test_candidate_marks_must_visit_only_with_excerpt_and_keeps_custom_name_hidden():
    by_id = {p.id: p for p in FixtureRepository(FIXTURE).places("osaka")}
    assert pipeline._candidate("c01", by_id["pl_fx_35"], must=True).must_visit is True
    assert pipeline._candidate("c01", by_id["pl_fx_35"]).must_visit is None
    no_excerpt = next(p for p in by_id.values() if not p.excerpt)
    assert pipeline._candidate("c01", no_excerpt, must=True).must_visit is None
    custom = recommend.custom_row("pl_custom_1", type("C", (), {"name": "비밀 카페", "lat": 34.67, "lng": 135.5,
                                                                "google_place_id": "g1"})(), "cafe")
    c = pipeline._candidate("c01", custom, must=True)
    assert c.name_ko == pipeline.CUSTOM_PROMPT_NAME and c.must_visit is None  # 발췌 없음 → 템플릿, 이름은 가림


def test_note_with_two_must_names_joined_by_particle_puts_both_in_route():
    # ps-5 실제 확인: "A이랑 B은 꼭 가고 싶어요"를 꼭 갈 곳으로 못 읽던 것
    repo = FixtureRepository(FIXTURE)
    ev = run(req(note="오사카성이랑 구로몬 시장은 꼭 가고 싶어요. 걷는 건 적게 해 주세요"), services(repo=repo))
    order = next(e for e in ev if e.type == "route").order
    assert {"pl_fx_01", "pl_fx_13"} <= set(order)
    meta = repo.rec_logs[-1]["meta"]["must_visit"]
    assert meta["note_names"] == 2 and meta["used"] == 2 and meta["unmatched"] == 0
