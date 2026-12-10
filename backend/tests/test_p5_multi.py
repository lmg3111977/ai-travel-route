"""P5 여러 날·여러 권역(D-073, D-079): 계약 하위 호환·날짜별 루트·날짜 사이 중복 0·꼭 갈 곳·채점 호출 수·바꾸기·구글 카운터.
가짜 LLM·가짜 구글·fixture(여러 묶음은 오사카 장소를 옮긴 가짜 도시). 네트워크·DB 없음."""
import asyncio
import json
import random
from dataclasses import replace as dc_replace
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import contract, guard, llm, main, multi, pipeline, routing
from app.contract import DoneEvent, IntroEvent, PlaceEvent, RouteEvent, RouteRequest, jst_today
from app.repo import FIXTURE_PATH, CityInfo, FixtureRepository
from tests.test_routes import BODY, parse_sse

MULTI = {**BODY, "duration": "multi", "days": 3, "budget": "high", "themes": ["sight", "food", "cafe"]}
FAKE_CITY = "fakecity"


def multi_req(**kw) -> RouteRequest:
    base = dict(trip_date=jst_today() + timedelta(days=2), duration="multi", days=3, budget="high", companion="solo",
                themes=["sight", "food", "cafe"], lesser_known="mid", seed=11)
    return RouteRequest(**{**base, **kw})


class CountingLLM(llm.PromptFakeLLM):
    def __init__(self) -> None:
        super().__init__()
        self.calls, self.users = 0, []

    async def stream(self, model, system, user):
        self.calls += 1
        self.users.append(user)
        async for c in super().stream(model, system, user):
            yield c


class TwoCityRepo(FixtureRepository):
    """오사카 fixture + 북쪽으로 옮긴 가짜 도시(여러 묶음 구조 확인용, 실제 근교 데이터 아님)."""

    def __init__(self) -> None:
        super().__init__(FIXTURE_PATH)
        base = super().cities()[0]
        shift = 0.5
        self._fake_city = CityInfo(FAKE_CITY, "가짜도시", base.bbox,
                                   {k: {"lat": v["lat"] + shift, "lng": v["lng"]} for k, v in base.start_points.items()})
        self._fake = [dc_replace(r, id=r.id.replace("pl_fx_", "pl_fk_"), lat=r.lat + shift) for r in super().places("osaka")]

    def cities(self):
        return [*super().cities(), self._fake_city]

    def places(self, city):
        return list(self._fake) if city == FAKE_CITY else super().places(city)

    def stations(self, city):
        return [] if city == FAKE_CITY else super().stations(city)


class BigRepo(FixtureRepository):
    """fixture 장소를 세 벌로 늘림(조금씩 옮김): 7일 × 하루 10곳 = 후보 70곳 → 채점 2회 확인용."""

    def __init__(self) -> None:
        super().__init__(FIXTURE_PATH)
        base = super().places("osaka")
        self._big = [dc_replace(r, id=f"{r.id}_{n}", name_ko=f"{r.name_ko}{n}", lat=r.lat + 0.004 * n,
                               lng=r.lng - 0.003 * n)  # 이름이 같으면 같은 브랜드로 묶임
                     for n in range(3) for r in base]

    def places(self, city):
        return list(self._big) if city == "osaka" else []


def services(repo=None, the_llm=None, walker=None):
    return pipeline.Services(repo=repo or FixtureRepository(FIXTURE_PATH), llm=the_llm or CountingLLM(),
                             model=llm.MODELS["haiku"], walker=walker or routing.FakeWalkRouter())


def run(r, svc):
    async def go():
        return [e async for e in pipeline.run_route(r, svc)]
    return asyncio.run(go())


def routes_of(events) -> list[RouteEvent]:
    return [e for e in events if e.type == "route"]


def check_days(events, svc, req: RouteRequest) -> dict:
    """날짜별 결정적 검사: 일수·장소 수 범위·날짜 사이 중복 0·그날 요일 휴무 위반 0·구간 상한(추정 분) 위반 0·이벤트 day."""
    assert events[-1].type == "done", events[-1]
    done = events[-1]
    rec = svc.repo.rec_logs[-1]
    routes = routes_of(events)
    assert done.days == req.days == len(routes) == len(rec["result"]["days"])
    assert [r.day for r in routes] == list(range(1, req.days + 1))
    all_ids = [pid for r in routes for pid in r.order]
    assert len(all_ids) == len(set(all_ids)), "날짜 사이 장소 중복"
    must = set(req.must_visit)
    by_city = {c.code: {p.id: p for p in svc.repo.places(c.code)} for c in svc.repo.cities()}
    stations = {c: svc.repo.stations(c) for c in by_city}
    cands = [pid for d in rec["result"]["days"] for pid in d["candidates"]]
    assert len(cands) == len(set(cands)), "날짜 사이 후보 중복(바꾸기 중복 0의 근거)"
    assert all(set(d["order"]) <= set(d["candidates"]) for d in rec["result"]["days"])
    place_days = {e.id: e.day for e in events if e.type == "place"}
    intro_days = {e.id: e.day for e in events if e.type == "intro"}
    for r, d in zip(routes, rec["result"]["days"]):
        assert d["order"] == r.order and r.base_city == d["base_city"] and r.region == d["region"]
        assert all(place_days[pid] == r.day and intro_days[pid] == r.day for pid in r.order)
        relaxed = d["limits"]["relaxed"]
        lo = 3 if "count" in relaxed else 5
        assert lo <= len(r.order) <= 7 or (len(r.order) > 7 and must), (r.day, len(r.order), relaxed)
        assert r.relaxed == relaxed
        rows = by_city[r.base_city]
        weekday = (req.trip_date + timedelta(days=r.day - 1)).isoweekday()
        assert all(pid in must or weekday not in (rows[pid].closed_days or ()) for pid in r.order), "그날 휴무 위반"
        cap = d["limits"]["leg_cap"]
        if cap is not None:
            pts = {"start": (r.start.lat, r.start.lng)} | {pid: (rows[pid].lat, rows[pid].lng) for pid in r.order}
            ch = routing.choice_table(pts, stations[r.base_city], *routing.walking(req.less_walking))
            seq = ["start", *r.order]
            over = [ch[(a, b)].minutes for a, b in zip(seq, seq[1:]) if ch[(a, b)].minutes > cap]
            assert not over, (r.day, over, cap)
            if "leg_cap" not in relaxed:
                assert cap == 30 if req.range == "city" else True  # 완화 안내가 없으면 단계 상한 그대로
    return rec


# ---------- 계약 ----------

def test_single_request_and_events_are_unchanged_by_p5():
    r = RouteRequest(**{**BODY, "trip_date": jst_today() + timedelta(days=1)})
    assert r.days is None and r.regions == [] and r.trip_regions() == ["kansai"]
    for ev in (PlaceEvent(id="pl_fx_01", name_ko="a", name_local="b", theme="sight", lat=1, lng=2),
               RouteEvent(order=[], legs=[]), IntroEvent(id="pl_fx_01", text="t", basis="template"),
               DoneEvent(rec_id="x"), contract.MustVisitClosed(id="pl_fx_01", name_ko="a", weekday=1)):
        body = json.loads(ev.model_dump_json())
        assert not {"day", "days", "region", "base_city"} & body.keys(), body
        if getattr(ev, "type", None) == "route":
            assert "relaxed" not in body and body["start"] is None  # 기존 None 필드는 그대로 남는다


def test_single_route_stream_and_rec_conditions_have_no_p5_keys():
    svc = services()
    events = run(RouteRequest(**{**BODY, "trip_date": jst_today() + timedelta(days=1), "seed": 3}), svc)
    assert events[-1].type == "done"
    for e in events:
        assert not {"day", "days", "region", "base_city"} & json.loads(e.model_dump_json()).keys()
    rec = svc.repo.rec_logs[-1]
    assert "days" not in rec["conditions"] and "regions" not in rec["conditions"]
    assert "days" not in rec["result"] and "limits" in rec["result"] and "multi" not in rec["meta"]


@pytest.mark.parametrize("body, field", [
    ({"duration": "multi"}, "여행 일수"),                        # 여러 날인데 일수 없음
    ({"duration": "full", "days": 3}, "여행 일수"),              # 일수는 여러 날에서만
    ({"duration": "multi", "days": 8}, "여행 일수"),
    ({"duration": "multi", "days": 1}, "여행 일수"),
    ({"duration": "multi", "days": 2, "regions": ["nowhere"]}, "여행 지역"),
])
def test_invalid_multi_fields_are_422_with_korean_field(body, field):
    c = TestClient(main.app)
    r = c.post("/api/routes", json={**BODY, **body})
    assert r.status_code == 422 and field in r.json()["hint"]


def test_regions_rules_give_korean_guidance(monkeypatch):
    monkeypatch.setitem(contract.REGIONS, "fakeland", (FAKE_CITY,))
    monkeypatch.setitem(contract.REGIONS, "otherland", ("othercity",))
    c = TestClient(main.app)
    r = c.post("/api/routes", json={**BODY, "regions": ["kansai", "fakeland"]})  # 하루에 두 묶음
    assert r.status_code == 422 and "여행 지역" in r.json()["hint"] and "여러 날" in r.json()["hint"]
    r = c.post("/api/routes", json={**BODY, "duration": "multi", "days": 2, "regions": ["kansai", "fakeland", "otherland"]})
    assert r.status_code == 422 and "여행 지역" in r.json()["hint"] and "적어요" in r.json()["hint"]
    ok = RouteRequest(**{**BODY, "duration": "multi", "days": 2, "regions": ["kansai", "fakeland", "kansai"]})
    assert ok.regions == ["kansai", "fakeland"]  # 중복은 합친다


# ---------- 날짜별 루트(한 묶음) ----------

@pytest.mark.parametrize("days", [2, 3, 5])
@pytest.mark.parametrize("seed", [1, 7, 23])
def test_fixed_multi_day_cases(days, seed):
    svc = services()
    req = multi_req(days=days, seed=seed)
    events = run(req, svc)
    rec = check_days(events, svc, req)
    assert svc.llm.calls == 1 and rec["meta"]["llm_calls"] == 1  # 일수만큼 채점 호출을 늘리지 않는다
    assert rec["meta"]["walk_calls"] <= routing.MULTI_MAX_WALK_CALLS
    assert set(rec["picked_ids"]) <= set(rec["candidate_ids"]) and rec["result"]["order"] == rec["picked_ids"]
    assert '"duration": "multi"' in svc.llm.users[0].split("\n", 1)[0]


@pytest.mark.parametrize("kw", [dict(range="near"), dict(range="far"), dict(less_walking=True),
                                dict(themes=["sight", "food"], budget="mid"), dict(lesser_known="high")])
def test_multi_day_conditions(kw):
    svc = services()
    req = multi_req(days=3, **kw)
    check_days(run(req, svc), svc, req)


def test_multi_is_deterministic_for_same_seed():
    a, b = services(), services()
    req = multi_req(days=4, seed=5)
    assert [r.order for r in routes_of(run(req, a))] == [r.order for r in routes_of(run(req, b))]


def test_too_many_days_for_one_theme_is_not_enough_before_claude():
    svc = services()
    events = run(multi_req(days=7, themes=["cafe"], budget="low"), svc)
    assert events[-1].type == "error" and events[-1].code == "NOT_ENOUGH_CANDIDATES" and "일수" in events[-1].hint
    assert svc.llm.calls == 0


def test_seven_days_with_many_candidates_takes_two_scoring_calls():
    svc = services(repo=BigRepo())
    req = multi_req(days=7, seed=3)
    rec = check_days(run(req, svc), svc, req)
    assert svc.llm.calls == 2 and rec["meta"]["multi"]["batches"] == 2
    assert all(len(llm.MULTI_ALIASES) >= u.count('{"alias"') for u in svc.llm.users)


def test_concurrent_scoring_calls_count_each_calls_tokens_once():
    """7일 두 채점 호출이 동시에 돌아도 호출마다 자기 사용량만 더한다(인스턴스 속성은 서로 덮어씀, USAGE_SINK는 따로)."""
    class UsageLLM(CountingLLM):
        def __init__(self) -> None:
            super().__init__()
            self.chunk_delay = 0.001

        async def stream(self, model, system, user):
            async for c in super().stream(model, system, user):
                await asyncio.sleep(self.chunk_delay)  # 두 호출이 번갈아 돌게
                yield c
            usage = {"input_tokens": len(user), "output_tokens": 1}
            self.last_usage = {"input_tokens": 10**6, "output_tokens": 10**6}  # 다른 호출 값으로 덮인 셈
            llm.USAGE_SINK.get().update(usage=usage, partial=False)

    svc = services(repo=BigRepo(), the_llm=UsageLLM())
    req = multi_req(days=7, seed=3)
    rec = check_days(run(req, svc), svc, req)
    assert svc.llm.calls == 2
    assert rec["tokens"] == {"input_tokens": sum(len(u) for u in svc.llm.users), "output_tokens": 2}


def test_multi_schema_uses_fifty_aliases_and_single_keeps_twenty():
    single, multi_s = llm.output_schema(), llm.output_schema(multi=True)
    assert single["properties"]["scores"]["items"]["properties"]["alias"]["enum"] == llm.ALIASES
    assert multi_s["properties"]["scores"]["items"]["properties"]["alias"]["enum"] == llm.MULTI_ALIASES
    assert len(llm.MULTI_ALIASES) == 50 and llm.MULTI_ALIASES[:20] == llm.ALIASES
    note = "여러 날 " + llm.MULTI_MARK  # 메모로는 여러 날 형식을 흉내 못 낸다(첫 줄만 본다)
    r = RouteRequest(**{**BODY, "trip_date": jst_today() + timedelta(days=1), "note": note})
    assert not llm.wants_multi(llm.build_user_prompt([], r))


def test_multi_fallback_still_gives_routes_without_duplicates():
    class Broken:
        async def stream(self, model, system, user):
            raise RuntimeError("down")
            yield ""  # pragma: no cover
    svc = services(the_llm=Broken())
    req = multi_req(days=3)
    events = run(req, svc)
    check_days(events, svc, req)
    assert events[-1].fallback is True and all(e.basis == "template" for e in events if e.type == "intro")


# ---------- 여러 묶음(가짜 데이터, 구조만) ----------

@pytest.mark.parametrize("days", [3, 4])
def test_multiple_regions_get_one_region_per_day(monkeypatch, days):
    monkeypatch.setitem(contract.REGIONS, "fakeland", (FAKE_CITY,))
    svc = services(repo=TwoCityRepo())
    req = multi_req(days=days, regions=["kansai", "fakeland"])
    events = run(req, svc)
    rec = check_days(events, svc, req)
    regions = [r.region for r in routes_of(events)]
    assert set(regions) == {"kansai", "fakeland"} and regions == sorted(regions, key=["kansai", "fakeland"].index)
    for r in routes_of(events):  # 그날 장소는 모두 그날 기준 도시의 장소
        prefix = "pl_fk_" if r.base_city == FAKE_CITY else "pl_fx_"
        assert r.region == ("fakeland" if r.base_city == FAKE_CITY else "kansai")
        assert all(pid.startswith(prefix) for pid in r.order)
    assert rec["meta"]["multi"]["regions"] == regions and svc.llm.calls == 1


def test_assign_regions_and_split_days_are_balanced_and_deterministic():
    assert multi.assign_regions(["a", "b"], 5, {"a": 10, "b": 40}) == ["a", "b", "b", "b", "b"]
    assert multi.assign_regions(["a", "b"], 2, {"a": 1, "b": 99}) == ["a", "b"]
    rows = FixtureRepository(FIXTURE_PATH).places("osaka")
    for k in (2, 3, 5, 7):
        g1 = multi.split_days(rows, k, random.Random(4))
        g2 = multi.split_days(rows, k, random.Random(4))
        assert [[r.id for r in g] for g in g1] == [[r.id for r in g] for g in g2]
        sizes = [len(g) for g in g1]
        assert len(g1) == k and sum(sizes) == len(rows) and max(sizes) - min(sizes) <= 1
        assert len({r.id for g in g1 for r in g}) == len(rows)


def test_walk_call_shares_split_fourteen_evenly():
    for d in range(2, 8):
        s = routing.walk_call_shares(d)
        assert len(s) == d and sum(s) == 14 and max(s) - min(s) <= 1 and max(s) <= routing.MAX_WALK_CALLS


# ---------- 꼭 갈 곳 ----------

def test_must_visit_is_on_exactly_one_day_and_closed_uses_that_days_weekday():
    repo = FixtureRepository(FIXTURE_PATH)
    closed = [r for r in repo.places("osaka") if r.closed_days][:3]
    assert len(closed) == 3
    for start in range(7):  # 여행 시작 요일을 돌려 가며
        svc = services()
        req = multi_req(days=3, seed=start, trip_date=jst_today() + timedelta(days=1 + start),
                        must_visit=[r.id for r in closed])
        events = run(req, svc)
        check_days(events, svc, req)
        routes = routes_of(events)
        placed = {pid: r.day for r in routes for pid in r.order}
        assert all(sum(pid in r.order for r in routes) == 1 for pid in req.must_visit)  # 100% 포함, 하루에만
        done = events[-1]
        want = []
        for r in closed:
            wd = (req.trip_date + timedelta(days=placed[r.id] - 1)).isoweekday()
            if wd in r.closed_days:
                want.append((r.id, wd, placed[r.id]))
        assert sorted((m.id, m.weekday, m.day) for m in done.must_visit_closed) == sorted(want)


def test_a_failing_day_sends_no_half_of_that_scoring_call(monkeypatch):
    """한 호출의 날들은 모두 정한 뒤에 보낸다: 둘째 날 루트 계산이 실패하면 첫째 날 핀도 나가지 않고, 대체(AI 없음)가
    모든 날을 다시 정해 핀은 장소마다 한 번만 나간다."""
    real, n = pipeline.route_for, [0]

    def flaky(*a, **kw):
        n[0] += 1
        if n[0] == 2:
            raise RuntimeError("boom")
        return real(*a, **kw)
    monkeypatch.setattr(pipeline, "route_for", flaky)
    svc, req = services(), multi_req(seed=3)
    events = run(req, svc)
    check_days(events, svc, req)
    pins = [e.id for e in events if e.type == "place"]
    assert n[0] == 2 + req.days and len(pins) == len(set(pins)) == sum(len(r.order) for r in routes_of(events))
    assert events[-1].fallback


def test_lodging_far_from_a_days_cluster_falls_back_to_auto_start_for_that_day(monkeypatch):
    """문장 숙소에서 상한 안 루트가 없는 날(꼭 갈 곳 없음)은 그날만 자동 출발점."""
    real_table, real, bad = routing.choice_table, pipeline.routable, []

    class Tagged(dict):
        start = None

    def table(pts, *a, **kw):  # 어느 출발점의 표인지 남긴다
        t = Tagged(real_table(pts, *a, **kw))
        t.start = pts["start"]
        return t

    def day1_fails(cands, ch, *a, **kw):  # 첫 호출 = 1일째 숙소 출발점 → 그 출발점·후보는 어느 걷기 설정으로도 안 됨
        key = ({c.id for c in cands}, ch.start)
        if not bad:
            bad.append(key)
        return False if key == bad[0] else real(cands, ch, *a, **kw)
    monkeypatch.setattr(routing, "choice_table", table)
    monkeypatch.setattr(pipeline, "routable", day1_fails)
    svc = services()
    req = multi_req(seed=5, note="숙소는 난바")
    events = run(req, svc)
    check_days(events, svc, req)
    assert svc.repo.rec_logs[-1]["meta"]["multi"]["start_sources"] == ["auto", "note_lodging", "note_lodging"]


def test_lodging_start_is_kept_over_walk_less_keyword_like_single_route(monkeypatch):
    """문장 숙소 + 걷기 싫어(문장): 걷기 적게로는 숙소에서 루트가 없고 컨트롤 설정(끔)으로는 되면, 단일 루트처럼 걷기 설정을
    되돌리고 모든 날 숙소 출발점을 지킨다(걷기 설정은 모든 날 하나)."""
    real_table, real = routing.choice_table, pipeline.routable
    less = tuple(routing.walking(True))

    class Tagged(dict):
        walk = None

    def table(pts, stations, *walk, **kw):
        t = Tagged(real_table(pts, stations, *walk, **kw))
        t.walk = tuple(walk)
        return t

    def no_walk_less(cands, ch, *a, **kw):
        return False if ch.walk == less else real(cands, ch, *a, **kw)
    monkeypatch.setattr(routing, "choice_table", table)
    monkeypatch.setattr(pipeline, "routable", no_walk_less)
    svc = services()
    req = multi_req(seed=5, note="숙소는 난바, 걷기 싫어")
    events = run(req, svc)
    check_days(events, svc, req)
    rec = svc.repo.rec_logs[-1]
    assert rec["meta"]["multi"]["start_sources"] == ["note_lodging"] * 3
    assert all("less_walking" not in d["limits"] for d in rec["result"]["days"])  # 컨트롤 값(끔) 그대로


@pytest.mark.parametrize("note,control,used", [
    ("우메다 근처 위주로", "city", "near"),  # near 지역이 출발점이 되는 경우(문장 출발점까지 반영해야 near)
    ("멀리까지 가도 돼", "city", "far"),
    ("걷기 싫어", "city", "city"),  # 범위 단서 없음
    ("멀리까지 가도 돼", "near", "near"),  # 컨트롤이 기본값이 아니면 컨트롤 그대로
])
def test_multi_note_hints_applied_range_follows_the_range_actually_used(note, control, used):
    """여러 날: 문장 단서로 실제 쓴 범위가 컨트롤과 다를 때만 meta.note_hints.applied에 "range"(limits.range와 같은 판단)."""
    svc = services()
    req = multi_req(seed=5, note=note, range=control)
    events = run(req, svc)
    assert events[-1].type == "done", events[-1]
    rec = svc.repo.rec_logs[-1]
    assert ("range" in rec["meta"]["note_hints"]["applied"]) == (used != control)
    assert {d["limits"].get("range", control) for d in rec["result"]["days"]} == {used}


# ---------- 바꾸기 ----------

@pytest.fixture
def client():
    svc = services()
    main.app.dependency_overrides[main.get_services] = lambda: svc
    yield TestClient(main.app), svc
    main.app.dependency_overrides.pop(main.get_services, None)


def _recommend(c, svc, **kw):
    events = parse_sse(c.post("/api/routes", json={**MULTI, **kw}).text)
    assert events[-1][0] == "done", events[-1]
    return svc.repo.rec_logs[-1], events


def test_multi_replace_changes_one_day_without_duplicates(client):
    c, svc = client
    rec, events = _recommend(c, svc, seed=2)
    days = rec["result"]["days"]
    themes = {d["id"]: d["theme"] for e, d in events if e == "place"}
    assert all(d.get("day") for e, d in events if e in ("place", "intro", "route"))
    day2 = days[1]
    others = {pid for d in days if d["day"] != 2 for pid in d["candidates"]}
    done_any = False
    for target in day2["order"]:
        r = c.post("/api/routes/replace", json={"rec_id": rec["id"], "replace_id": target, "kept_ids": day2["order"],
                                                "exclude_ids": [], "day": 2})
        if r.status_code == 409:
            continue
        assert r.status_code == 200, r.json()
        body = r.json()
        new = body["place"]["id"]
        assert new in day2["candidates"] and new not in others and new not in day2["order"]
        assert themes[target] == body["place"]["theme"]
        assert body["route"]["day"] == 2 and body["place"]["day"] == 2 and body["intro"]["day"] == 2
        assert body["route"]["base_city"] == days[1]["base_city"] and body["route"]["start"]["code"] == \
            day2["limits"]["start_point"]
        assert set(body["route"]["order"]) == (set(day2["order"]) - {target}) | {new}
        done_any = True
        # 이어서 바꿔도(바꾼 루트로 다시) 그날 후보 안에서만 → 다른 날과 겹치지 않는다
        kept = body["route"]["order"]
        r2 = c.post("/api/routes/replace", json={"rec_id": rec["id"], "replace_id": new, "kept_ids": kept,
                                                 "exclude_ids": [target], "day": 2})
        assert r2.status_code == 409 or r2.json()["place"]["id"] in set(day2["candidates"]) - others
    assert done_any


def test_replace_day_must_match_rec_kind(client):
    c, svc = client
    rec, _ = _recommend(c, svc, seed=4)
    order = rec["result"]["days"][0]["order"]
    base = {"rec_id": rec["id"], "replace_id": order[0], "kept_ids": order, "exclude_ids": []}
    for extra in ({}, {"day": 4}):  # 여러 날 rec에 day 없음·범위 밖
        r = c.post("/api/routes/replace", json={**base, **extra})
        assert r.status_code == 422 and "바꿀 날" in r.json()["hint"]
    other = rec["result"]["days"][1]["order"]
    r = c.post("/api/routes/replace", json={**base, "day": 1, "kept_ids": [*order[:-1], other[0]],
                                            "replace_id": order[0]})
    assert r.status_code == 422  # 다른 날 장소를 이 날 루트로 보냄
    events = parse_sse(c.post("/api/routes", json={**BODY, "seed": 1}).text)
    single = svc.repo.rec_logs[-1]
    assert events[-1][0] == "done"
    o = single["result"]["order"]
    r = c.post("/api/routes/replace", json={"rec_id": single["id"], "replace_id": o[0], "kept_ids": o,
                                            "exclude_ids": [], "day": 1})
    assert r.status_code == 422 and "바꿀 날" in r.json()["hint"]


# ---------- 구글 카운터 ----------

class CountingWalker(routing.FakeWalkRouter):
    real_calls = True

    def __init__(self) -> None:
        self.calls = 0

    async def walk(self, a, b):
        self.calls += 1
        return await super().walk(a, b)


def test_multi_takes_fourteen_routes_and_gives_back_unused():
    walker = CountingWalker()
    svc = services(walker=walker)
    g = guard.Guard(limiter=guard.MemoryLimiter())
    main.app.dependency_overrides[main.get_services] = lambda: svc
    main.app.dependency_overrides[main.get_guard] = lambda: g
    try:
        c = TestClient(main.app)
        day = guard.la_day_start(datetime.now(UTC))
        for days in (2, 3, 5, 7):
            before, calls = g.limiter.count("google:routes", day), walker.calls
            r = c.post("/api/routes", json={**MULTI, "days": days, "seed": days})
            assert r.status_code == 200 and parse_sse(r.text)[-1][0] == "done"
            rec = svc.repo.rec_logs[-1]
            used = walker.calls - calls
            assert used == rec["meta"]["walk_calls"] == rec["google_calls"] <= routing.MULTI_MAX_WALK_CALLS
            assert g.limiter.count("google:routes", day) - before == used  # 14 중 안 쓴 만큼 돌려줬다
        # 남은 몫이 14보다 적으면 여러 날은 거절, 단일(7)은 받는다
        g.limiter.take("google:routes", day, g.google_routes_cap - g.limiter.count("google:routes", day) - 13,
                       g.google_routes_cap)
        r = c.post("/api/routes", json=MULTI)
        assert r.status_code == 429 and r.json()["cap"] == "google"
        assert c.post("/api/routes", json=BODY).status_code == 200
    finally:
        main.app.dependency_overrides.pop(main.get_services, None)
        main.app.dependency_overrides.pop(main.get_guard, None)


def test_routes_per_request_by_duration():
    assert guard.routes_per_request("multi") == 14 == routing.MULTI_MAX_WALK_CALLS
    assert guard.routes_per_request("full") == guard.routes_per_request("half") == routing.MAX_WALK_CALLS


# ---------- 같은 브랜드 여러 지점(극한 점검) ----------

class DupBrandRepo(FixtureRepository):
    """fixture + 맛집 한 곳을 다섯 지점으로 복제(같은 브랜드, 위치만 다름)."""

    def __init__(self) -> None:
        super().__init__(FIXTURE_PATH)
        base = super().places("osaka")
        food = next(r for r in base if r.theme == "food")
        self._rows = base + [dc_replace(food, id=f"pl_dup_{n}", name_ko=f"스키야 {n}호점", name_local=f"すき家 {n}号店",
                                        lat=food.lat + 0.01 * n, lng=food.lng - 0.008 * n) for n in range(5)]

    def places(self, city):
        return list(self._rows) if city == "osaka" else super().places(city)


def test_same_brand_branches_do_not_spread_over_days():
    svc = services(repo=DupBrandRepo())
    req = multi_req(days=3, seed=4)
    rec = check_days(run(req, svc), svc, req)
    cands = [pid for d in rec["result"]["days"] for pid in d["candidates"]]
    assert sum(pid.startswith("pl_dup_") for pid in cands) <= 1
