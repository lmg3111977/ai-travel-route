"""S3 실제 파이프라인 시험: FakeLLM·가짜 구글 응답·fixture 저장소. 네트워크·DB 없음."""
import asyncio
import json
import random
from datetime import timedelta
from pathlib import Path

import pytest

from app import llm, pipeline, recommend, routing
from app.contract import ErrorCode, RouteRequest, jst_today
from app.repo import FixtureRepository
from app.status import FakeStatusChecker

FIXTURE = Path(__file__).resolve().parent.parent / "app" / "fixtures" / "osaka_places.json"
RECORDED = sorted((Path(__file__).resolve().parent / "fixtures" / "llm").glob("haiku-*.json"))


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
    """응답 문자열(또는 예외)을 차례로 돌려주는 시험용 LLM. 호출 수를 센다."""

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
        for i in range(0, len(r), 7):
            if self.delay_s:
                await asyncio.sleep(self.delay_s)
            yield r[i:i + 7]
        self.last_usage = {"input_tokens": 10, "output_tokens": 5}


def answer(picks, spares, stay=50, intro="조용히 둘러보기 좋은 곳이에요."):
    return json.dumps({"picks": [{"alias": a, "stay_min": stay, "intro": intro} for a in picks],
                       "spares": spares}, ensure_ascii=False)


def services(llm_obj=None, repo=None, status=None, walker=None, **settings):
    return pipeline.Services(
        repo=repo or FixtureRepository(FIXTURE),
        llm=llm_obj or llm.PromptFakeLLM(),
        model=llm.MODELS["haiku"],
        status=status or FakeStatusChecker(),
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
    assert stages == ["filtering", "selecting", "checking", "routing", "writing"]
    first_place, route_i = t.index("place"), t.index("route")
    assert first_place < t.index("route") < t.index("intro")
    assert all(x in ("place", "place_removed", "stage") for x in t[first_place:route_i])
    assert t.count("intro") == len(final_ids(ev))
    assert ev[-1].rec_id == ev[0].rec_id and ev[-1].fallback is False


def test_recorded_haiku_fixture_runs_without_fallback():
    ev = run(req(), services(llm.FakeLLM(RECORDED[:1])))
    assert ev[-1].type == "done" and ev[-1].fallback is False
    assert 5 <= len(places(ev)) <= 7


# --- 검증기: 지어낸 ID ---

def test_fabricated_alias_is_never_sent_and_counted():
    repo = FixtureRepository(FIXTURE)
    # 후보 15곳만 남는 조건이면 c16~c20은 지어낸 별칭
    r = req(duration="half", budget="mid", lesser_known="low")  # 후보 18곳
    cands = recommend.select_candidates(
        recommend.filter_places(repo.places("osaka"), r, repo.cities()[0]), r, random.Random(42))
    n = len(cands)
    assert n < 20, "이 시험은 후보가 20곳 미만인 조건이 필요하다"
    fake = f"c{n + 1:02d}"
    script = ScriptLLM([answer([fake, "c01", "c02", "c03"], ["c04", "c05"])] * 2)
    ev = run(r, services(script, repo=repo))
    sent = {e.id for e in places(ev)}
    assert sent <= {c.id for c in cands}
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
    bad = ScriptLLM(['{"picks": [{"alias": "c01", "stay_min": 50, "intro": "x"}], "spares": []}'])
    ev = run(req(), services(bad, repo=repo))
    assert bad.calls == 2
    assert ev[-1].type == "done" and ev[-1].fallback is True
    rec = repo.rec_logs[-1]
    assert rec["fallback_reason"] == "invalid_output"
    cand_ids = rec["candidate_ids"]
    assert rec["picked_ids"] == cand_ids[:recommend.FALLBACK_COUNT["full"]]
    intros = [e for e in ev if e.type == "intro"]
    assert intros and all(i.basis == "template" for i in intros)


def test_second_attempt_success_is_not_fallback():
    good = answer(["c01", "c02", "c03", "c04", "c05"], ["c06", "c07"])
    script = ScriptLLM(['{"picks": [', good])
    ev = run(req(), services(script))
    assert script.calls == 2 and ev[-1].fallback is False


def test_llm_exception_falls_back():
    repo = FixtureRepository(FIXTURE)
    ev = run(req(), services(ScriptLLM([RuntimeError("boom")]), repo=repo))
    assert ev[-1].type == "done" and ev[-1].fallback is True
    assert repo.rec_logs[-1]["fallback_reason"] == "llm_error"


def test_pins_sent_before_failure_are_kept():
    script = ScriptLLM([answer(["c03", "c04", "c05", "c06", "c07", "c08", "c09", "c10"], ["c11", "c12"])] * 2)
    ev = run(req(), services(script))
    sent = [e.id for e in places(ev)]
    assert ev[-1].fallback is True
    assert len(sent) == len(set(sent))      # 같은 핀을 두 번 보내지 않는다
    assert len(sent) >= 7


# --- 시간 제한 ---

def test_claude_over_timeout_gives_ai_less_result():
    repo = FixtureRepository(FIXTURE)
    slow = ScriptLLM([answer(["c01", "c02", "c03", "c04", "c05"], ["c06", "c07"])], delay_s=0.05)
    ev = run(req(), services(slow, repo=repo, llm_timeout_s=0.1))
    assert ev[-1].type == "done" and ev[-1].fallback is True
    assert repo.rec_logs[-1]["fallback_reason"] == "llm_timeout"


def test_server_deadline_gives_upstream_timeout():
    repo = FixtureRepository(FIXTURE)
    hang = FakeStatusChecker(delay_s=5)
    ev = run(req(), services(repo=repo, status=hang, deadline_s=0.3, status_timeout_s=10))
    assert ev[-1].type == "error" and ev[-1].code == ErrorCode.UPSTREAM_TIMEOUT
    assert repo.rec_logs[-1]["status"] == "error"


def test_default_time_limits_match_design():
    s = pipeline.Settings()
    assert (s.deadline_s, s.llm_timeout_s) == (50, 30)


# --- 영업 확인 ---

def test_closed_place_removed_and_replaced_by_spare():
    script = ScriptLLM([answer(["c01", "c02", "c03", "c04", "c05"], ["c06", "c07"])])
    repo = FixtureRepository(FIXTURE)
    r = req()
    cands = recommend.select_candidates(
        recommend.filter_places(repo.places("osaka"), r, repo.cities()[0]), r, random.Random(42))
    closed = cands[0]
    assert closed.google_place_id
    status = FakeStatusChecker({closed.google_place_id: "CLOSED_PERMANENTLY"})
    ev = run(r, services(script, repo=repo, status=status))
    removed = [e for e in ev if e.type == "place_removed"]
    assert removed[0].id == closed.id and removed[0].reason == "closed"
    assert closed.id not in final_ids(ev)
    assert repo.rec_logs[-1]["candidate_ids"][5] in {e.id for e in places(ev)}  # 예비 c06(파이프라인의 MMR 순서)이 들어옴
    assert repo.rec_logs[-1]["google_calls"] == 0  # 가짜 응답은 구글 호출로 세지 않는다(A-1)


def test_google_calls_count_only_real_checker():
    class RealLike(FakeStatusChecker):
        real_calls = True
    repo = FixtureRepository(FIXTURE)
    script = ScriptLLM([answer(["c01", "c02", "c03", "c04", "c05"], ["c06", "c07"])])
    run(req(), services(script, repo=repo, status=RealLike()))
    rec = repo.rec_logs[-1]
    assert rec["google_calls"] == 7  # 고른 5곳 + 예비 2곳(난바 6km 안 fixture 장소는 모두 place_id 있음)


def test_status_error_keeps_place():
    class Broken:
        async def check(self, gid):
            raise RuntimeError("network")
    ev = run(req(), services(status=Broken()))
    assert ev[-1].type == "done"
    assert not [e for e in ev if e.type == "place_removed" and e.reason == "closed"]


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
    # seed 2는 최종 순서에 커뮤니티 픽과 아닌 곳이 섞여 나온다(분모·분자가 틀리면 값이 달라짐)
    run(req(lesser_known="high", seed=2), services(repo=repo))
    rec = repo.rec_logs[-1]
    ratio = rec["meta"]["community_pick_ratio"]
    by_id = {r.id: r for r in repo.places("osaka")}
    order = rec["result"]["order"]
    expected = sum(by_id[pid].is_community_pick for pid in order) / len(order)
    assert 0 < expected < 1
    assert ratio == pytest.approx(expected)


# --- 1회차 리뷰 반영 ---

def test_fallback_uses_template_intro_even_for_pins_from_failed_attempt():
    excerpt_alias = "c01"
    script = ScriptLLM([answer([excerpt_alias, "c02", "c03", "c04", "c05", "c06", "c07", "c08"], ["c09", "c10"])] * 2)
    ev = run(req(), services(script))
    assert ev[-1].fallback is True
    assert all(e.basis == "template" for e in ev if e.type == "intro")


def test_slow_status_for_one_place_keeps_other_closed_results():
    class Mixed:
        real_calls = False

        def __init__(self, closed_gid, slow_gid):
            self.closed_gid, self.slow_gid = closed_gid, slow_gid

        async def check(self, gid):
            if gid == self.slow_gid:
                await asyncio.sleep(5)
            return "CLOSED_PERMANENTLY" if gid == self.closed_gid else "OPERATIONAL"

    repo = FixtureRepository(FIXTURE)
    r = req()
    run(r, services(repo=repo))  # 같은 seed의 후보(R1: MMR 순서)를 rec_log에서 얻는다
    by_id = {p.id: p for p in repo.places("osaka")}
    cands = [by_id[i] for i in repo.rec_logs[-1]["candidate_ids"]]
    script = ScriptLLM([answer(["c01", "c02", "c03", "c04", "c05"], ["c06", "c07"])])
    ev = run(r, services(script, repo=repo, status=Mixed(cands[0].google_place_id, cands[1].google_place_id),
                         status_timeout_s=0.2))
    assert any(e.type == "place_removed" and e.id == cands[0].id for e in ev)
    assert repo.rec_logs[-1]["meta"]["status_failures"] == 1


def test_meta_records_error_code_and_llm_error_type():
    repo = FixtureRepository(FIXTURE)
    run(req(), services(ScriptLLM([ValueError("x")]), repo=repo))
    assert repo.rec_logs[-1]["meta"]["llm_error"] == "ValueError"
    run(req(duration="half", start_point="umeda", themes=["cafe"], budget="low"), services(repo=repo))
    assert repo.rec_logs[-1]["meta"]["error_code"] == "NOT_ENOUGH_CANDIDATES"


def test_fabricated_spare_alias_is_counted():
    repo = FixtureRepository(FIXTURE)
    r = req(duration="half", budget="mid", lesser_known="low")  # 후보 18곳 → c20은 지어낸 별칭
    script = ScriptLLM([answer(["c01", "c02", "c03"], ["c04", "c20"])] * 2)
    run(r, services(script, repo=repo))
    assert repo.rec_logs[-1]["meta"]["invalid_aliases"] >= 1


def test_retry_success_records_first_failure():
    repo = FixtureRepository(FIXTURE)
    good = answer(["c01", "c02", "c03", "c04", "c05"], ["c06", "c07"])
    run(req(), services(ScriptLLM(['{"picks": [', good]), repo=repo))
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
    assert route.legs and len(route.legs) == len(route.order) == len(route.timeline)
    for leg in route.legs:
        if leg.mode == "walk":
            assert leg.polyline and not leg.estimated  # 가짜 Routes가 성공
        else:
            assert leg.estimated and leg.maps_url and "travelmode=transit" in leg.maps_url and leg.polyline is None


def test_time_overflow_emits_place_removed_time_before_route():
    script = ScriptLLM([answer(["c01", "c02", "c03", "c04"], ["c05", "c06"], stay=120)])
    ev = run(req(duration="half"), services(script))
    t = types(ev)
    removed = [e for e in ev if e.type == "place_removed" and e.reason == "time"]
    assert removed and all(t.index("place_removed") < t.index("route") for _ in removed)
    assert not {e.id for e in removed} & set(final_ids(ev))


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
    slow = ScriptLLM([answer(["c01", "c02", "c03", "c04", "c05"], ["c06", "c07"])], delay_s=0.05)
    run(req(), services(slow, repo=repo, llm_timeout_s=0.1))
    assert repo.rec_logs[-1]["meta"]["tokens_partial"] is True


def test_finished_llm_attempt_tokens_are_complete():
    repo = FixtureRepository(FIXTURE)
    ok = ScriptLLM([answer(["c01", "c02", "c03", "c04", "c05"], ["c06", "c07"])])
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
    plan = asyncio.run(routing.plan({"lat": rows[0].lat, "lng": rows[0].lng}, [(r, 30) for r in rows], "10:00",
                                    "full", Walker(), on_walk_calls=reported.append))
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
