"""R2b POST /api/routes/replace: 한 장소를 그 rec의 같은 테마 후보로 바꾸고 순서·구간·타임라인을 다시 계산한다(Claude 안 부름)."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import guard, llm, main, pipeline, routing
from app.repo import FIXTURE_PATH, FixtureRepository
from app.status import FakeStatusChecker
from tests.test_routes import BODY, parse_sse

REAL_FITS = routing.fits
SEED = 1


class CountingLLM:
    def __init__(self) -> None:
        self.inner, self.calls = llm.PromptFakeLLM(), 0

    async def stream(self, model, system, user):
        self.calls += 1
        async for chunk in self.inner.stream(model, system, user):
            yield chunk


@pytest.fixture
def svc():
    return pipeline.Services(repo=FixtureRepository(FIXTURE_PATH), llm=CountingLLM(), model=llm.MODELS["haiku"],
                             status=FakeStatusChecker(), walker=routing.FakeWalkRouter())


@pytest.fixture(autouse=True)
def all_candidates_fit(monkeypatch):
    """추천 seed가 무작위라 남은 후보가 시간창에 드는지는 실행마다 다르다(전체 실행에서 가끔 409로 실패했던 원인).
    후보 고르기 규칙을 보는 시험은 시간창을 고정하고, 시간창 건너뛰기는 아래 전용 시험이 본다."""
    monkeypatch.setattr(routing, "fits", lambda *a, **k: True)


@pytest.fixture
def client(svc):
    main.app.dependency_overrides[main.get_services] = lambda: svc
    yield TestClient(main.app)
    main.app.dependency_overrides.pop(main.get_services, None)


def recommend(client, svc, **kw):
    events = parse_sse(client.post("/api/routes", json={**BODY, **kw}).text)
    assert events[-1][0] == "done"
    rec = svc.repo.rec_logs[-1]
    themes = {d["id"]: d["theme"] for e, d in events if e == "place"}
    return rec, themes


def body(rec, replace_id, **kw):
    order = rec["result"]["order"]
    return {"rec_id": rec["id"], "replace_id": replace_id, "kept_ids": order, "exclude_ids": [], **kw}


def same_theme_spares(rec, themes, replace_id, repo):
    theme = themes[replace_id]
    by_id = {r.id: r for r in repo.places("osaka")}
    return [c for c in rec["candidate_ids"] if by_id[c].theme == theme and c not in rec["result"]["order"]]


def test_replace_picks_same_theme_unused_candidate_and_reroutes_without_claude(client, svc, monkeypatch):
    # 빼는 곳 없는 재계산을 보므로 실제 시간창 검사를 쓴다(늘 True면 안 맞는 후보가 뽑혀 plan이 한 곳을 빼 간헐 실패).
    # 맞는 후보가 있는지는 추천 seed에 달려 있어 seed를 고정한다(무작위면 가끔 409).
    monkeypatch.setattr(routing, "fits", REAL_FITS)
    rec, themes = recommend(client, svc, seed=SEED)
    calls = svc.llm.calls
    old = rec["result"]["order"][0]
    r = client.post("/api/routes/replace", json=body(rec, old))
    assert r.status_code == 200, r.text
    out = r.json()
    new = out["place"]["id"]
    assert new in rec["candidate_ids"] and new not in rec["result"]["order"]
    assert out["place"]["theme"] == themes[old]
    assert out["intro"]["id"] == new and out["intro"]["basis"] == "template"
    route = out["route"]
    assert sorted(route["order"]) == sorted([*(i for i in rec["result"]["order"] if i != old), new])
    assert [leg["to"] for leg in route["legs"]] == route["order"] == [t["id"] for t in route["timeline"]]
    assert route["legs"][0]["from"] == "start"
    # 시간창: 출발 10:00 + full 8시간(가짜 도보는 추정보다 빠를 수 있어 넘치지 않는다)
    assert route["timeline"][0]["arrive"] >= BODY.get("start_time", "10:00")
    assert route["timeline"][-1]["depart"] <= "18:00"
    assert svc.llm.calls == calls  # Claude(가짜 LLM)를 부르지 않는다


def test_replace_respects_exclude_ids(client, svc):
    rec, themes = recommend(client, svc)
    old = rec["result"]["order"][0]
    spares = same_theme_spares(rec, themes, old, svc.repo)
    assert len(spares) >= 2
    r = client.post("/api/routes/replace", json=body(rec, old, exclude_ids=spares[:-1]))
    assert r.status_code == 200 and r.json()["place"]["id"] == spares[-1]


def test_replace_skips_closed_candidate(client, svc):
    rec, themes = recommend(client, svc)
    old = rec["result"]["order"][0]
    spares = same_theme_spares(rec, themes, old, svc.repo)
    by_id = {p.id: p for p in svc.repo.places("osaka")}
    closed, open_ = spares[-2], spares[-1]
    svc.status = FakeStatusChecker({by_id[closed].google_place_id: "CLOSED_PERMANENTLY"})
    r = client.post("/api/routes/replace", json=body(rec, old, exclude_ids=spares[:-2]))
    assert r.status_code == 200 and r.json()["place"]["id"] == open_


def test_replace_skips_candidate_that_does_not_fit_time_window(client, svc, monkeypatch):
    rec, themes = recommend(client, svc)
    old = rec["result"]["order"][0]
    spares = same_theme_spares(rec, themes, old, svc.repo)
    too_far, ok = spares[-2], spares[-1]
    monkeypatch.setattr(routing, "fits", lambda start, stops, duration, stations=(): stops[-1][0].id != too_far)
    r = client.post("/api/routes/replace", json=body(rec, old, exclude_ids=spares[:-2]))
    assert r.status_code == 200 and r.json()["place"]["id"] == ok


def test_replace_with_no_candidate_left_is_not_enough(client, svc):
    rec, themes = recommend(client, svc)
    old = rec["result"]["order"][0]
    spares = same_theme_spares(rec, themes, old, svc.repo)
    r = client.post("/api/routes/replace", json=body(rec, old, exclude_ids=spares))
    assert r.status_code == 409
    assert r.json()["type"] == "error" and r.json()["code"] == "NOT_ENOUGH_CANDIDATES"


def test_unknown_or_expired_rec_is_404(client, svc):
    rec, _ = recommend(client, svc)
    old = rec["result"]["order"][0]
    r = client.post("/api/routes/replace", json=body(rec, old, rec_id=str(uuid.uuid4())))
    assert r.status_code == 404 and r.json()["code"] == "REC_NOT_FOUND"
    rec["created_at"] = datetime.now(timezone.utc) - timedelta(hours=25)  # 24시간 지난 rec
    r = client.post("/api/routes/replace", json=body(rec, old))
    assert r.status_code == 404 and r.json()["code"] == "REC_NOT_FOUND"


@pytest.mark.parametrize("patch", [
    {"replace_id": "pl_fx_99"},           # 루트에 없는 장소
    {"kept_ids": ["pl_fx_98"]},           # 그 rec의 후보가 아닌 장소
    {"rec_id": "not-a-uuid"},
    {"exclude_ids": [f"pl_x{i}" for i in range(41)]},
])
def test_invalid_replace_request_is_422(client, svc, patch):
    rec, _ = recommend(client, svc)
    b = body(rec, rec["result"]["order"][0])
    if "kept_ids" in patch:
        patch = {"kept_ids": [*b["kept_ids"], *patch["kept_ids"]]}
    r = client.post("/api/routes/replace", json={**b, **patch})
    assert r.status_code == 422 and r.json()["code"] == "INVALID_REQUEST"


def test_replace_rate_limit_uses_its_own_key(client, svc):
    g = guard.Guard(limiter=guard.MemoryLimiter(), ip_cap=1, replace_ip_cap=2)
    main.app.dependency_overrides[main.get_guard] = lambda: g
    rec, _ = recommend(client, svc)  # 추천 1회로 추천 IP 몫(1)을 다 씀
    old = rec["result"]["order"][0]
    for _ in range(2):  # 바꾸기는 따로 센다
        assert client.post("/api/routes/replace", json=body(rec, old)).status_code == 200
    r = client.post("/api/routes/replace", json=body(rec, old))
    assert r.status_code == 429 and r.json()["code"] == "RATE_LIMITED"
    hour = guard.hour_start(datetime.now(timezone.utc))
    ip = guard.ip_key(guard.client_ip(None, "testclient"), g.ip_hash_key)
    assert g.limiter.count(ip, hour) == 1 and g.limiter.count("replace:" + ip, hour) == 2


def test_replace_counts_google_calls_and_returns_unused():
    class RealStatus(FakeStatusChecker):
        real_calls = True

    class RealWalk(routing.FakeWalkRouter):
        real_calls = True

    live = pipeline.Services(repo=FixtureRepository(FIXTURE_PATH), llm=CountingLLM(), model=llm.MODELS["haiku"],
                             status=RealStatus(), walker=RealWalk(), llm_label="claude-haiku-5-5")
    g = guard.Guard(limiter=guard.MemoryLimiter())
    main.app.dependency_overrides[main.get_services] = lambda: live
    main.app.dependency_overrides[main.get_guard] = lambda: g
    try:
        c = TestClient(main.app)
        rec, _ = recommend(c, live)
        day = guard.la_day_start(datetime.now(timezone.utc))
        before = (g.limiter.count("google:place", day), g.limiter.count("google:routes", day),
                  g.limiter.count("global:rec", guard.jst_day_start(datetime.now(timezone.utc))))
        r = c.post("/api/routes/replace", json=body(rec, rec["result"]["order"][0]))
        assert r.status_code == 200
        walks = sum(1 for leg in r.json()["route"]["legs"] if leg["mode"] == "walk")
        assert g.limiter.count("google:place", day) == before[0] + 1  # 영업 확인 1곳
        assert g.limiter.count("google:routes", day) == before[1] + walks
        assert g.limiter.count("global:rec", guard.jst_day_start(datetime.now(timezone.utc))) == before[2]
    finally:
        main.app.dependency_overrides.pop(main.get_services, None)


def _live_status_client(g):
    class RealStatus(FakeStatusChecker):
        real_calls = True

    live = pipeline.Services(repo=FixtureRepository(FIXTURE_PATH), llm=CountingLLM(), model=llm.MODELS["haiku"],
                             status=RealStatus(), walker=routing.FakeWalkRouter())
    main.app.dependency_overrides[main.get_services] = lambda: live
    main.app.dependency_overrides[main.get_guard] = lambda: g
    return TestClient(main.app), live


def test_replace_has_its_own_daily_place_sub_cap():
    """바꾸기만으로 google:place 하루 몫을 다 써서 추천이 막히지 않게, 바꾸기 전용 하루 몫(google:place:replace)을 먼저 잡는다."""
    g = guard.Guard(limiter=guard.MemoryLimiter())
    try:
        c, live = _live_status_client(g)
        rec, _ = recommend(c, live)
        day = guard.la_day_start(datetime.now(timezone.utc))
        g.limiter.take("google:place:replace", day, g.replace_place_cap, g.replace_place_cap)  # 바꾸기 몫을 다 쓴 상태
        place_before = g.limiter.count("google:place", day)
        r = c.post("/api/routes/replace", json=body(rec, rec["result"]["order"][0]))
        assert r.status_code == 429 and r.json()["code"] == "DAILY_CAP" and r.json()["cap"] == "google"
        assert r.json()["hint"] == main.REPLACE_CAP_HINT  # 추천은 열려 있으니 전체 마감 문구가 아님
        assert g.limiter.count("google:place", day) == place_before  # 전체 몫은 잡지 않았다(돌려줌)
        assert g.limiter.count("google:place:replace", day) == g.replace_place_cap
    finally:
        main.app.dependency_overrides.pop(main.get_services, None)
        main.app.dependency_overrides.pop(main.get_guard, None)


def test_replace_gives_back_sub_cap_when_overall_place_cap_is_full():
    """바꾸기 몫은 잡았는데 전체 google:place가 찼으면 429, 바꾸기 몫도 돌려준다(새지 않음)."""
    g = guard.Guard(limiter=guard.MemoryLimiter())
    try:
        c, live = _live_status_client(g)
        rec, _ = recommend(c, live)
        day = guard.la_day_start(datetime.now(timezone.utc))
        left = g.google_place_cap - g.limiter.count("google:place", day)
        g.limiter.take("google:place", day, left, g.google_place_cap)  # 전체 몫을 다 쓴 상태
        sub_before = g.limiter.count("google:place:replace", day)
        r = c.post("/api/routes/replace", json=body(rec, rec["result"]["order"][0]))
        assert r.status_code == 429 and r.json()["code"] == "DAILY_CAP" and r.json()["cap"] == "google"
        assert g.limiter.count("google:place:replace", day) == sub_before
        assert g.limiter.count("google:place", day) == g.google_place_cap
    finally:
        main.app.dependency_overrides.pop(main.get_services, None)
        main.app.dependency_overrides.pop(main.get_guard, None)


def test_replace_counts_both_place_keys_and_returns_unused():
    g = guard.Guard(limiter=guard.MemoryLimiter())
    try:
        c, live = _live_status_client(g)
        rec, _ = recommend(c, live)
        day = guard.la_day_start(datetime.now(timezone.utc))
        place_before = g.limiter.count("google:place", day)
        r = c.post("/api/routes/replace", json=body(rec, rec["result"]["order"][0]))
        assert r.status_code == 200
        assert g.limiter.count("google:place:replace", day) == 1  # 영업 확인 1곳만 남고 나머지는 돌려줌
        assert g.limiter.count("google:place", day) == place_before + 1
    finally:
        main.app.dependency_overrides.pop(main.get_services, None)
        main.app.dependency_overrides.pop(main.get_guard, None)


def test_db_get_rec_log_reads_done_rec_within_ttl(monkeypatch):
    from app import repo as repo_mod

    seen = {}

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params):
            seen["sql"], seen["params"] = sql, params
            row = ("r1", {"duration": "full"}, ["pl_a"], {"order": ["pl_a"]}) if params[0] == "r1" else None
            return type("Cur", (), {"fetchone": lambda self: row})()

    db = repo_mod.DbRepository("postgresql://x")
    monkeypatch.setattr(db, "_connect", lambda: Conn())
    assert db.get_rec_log("r1") == {"id": "r1", "conditions": {"duration": "full"}, "candidate_ids": ["pl_a"],
                                    "result": {"order": ["pl_a"]}}
    assert "status = 'done'" in seen["sql"] and seen["params"][1] == repo_mod.REC_REPLACE_TTL
    assert db.get_rec_log("nope") is None


def test_route_place_gone_from_data_is_404_not_422(client, svc):
    rec, _ = recommend(client, svc)
    order = rec["result"]["order"]
    gone = order[-1]
    places = svc.repo._places
    svc.repo._places = [p for p in places if p.id != gone]  # 데이터를 다시 적재해 그 장소가 빠진 경우
    r = client.post("/api/routes/replace", json=body(rec, order[0]))
    assert r.status_code == 404 and r.json()["code"] == "REC_NOT_FOUND"


def test_replace_works_after_recommend_with_note(client, svc):
    """R3: rec_log.conditions에는 note가 없다 → 바꾸기는 note 없이 그 조건으로 동작한다."""
    events = parse_sse(client.post("/api/routes", json={**BODY, "note": "야경 좋아함"}).text)
    assert events[-1][0] == "done"
    rec = svc.repo.rec_logs[-1]
    assert "note" not in rec["conditions"]
    r = client.post("/api/routes/replace", json=body(rec, rec["result"]["order"][0]))
    assert r.status_code == 200, r.text
