import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import llm, main, pipeline, routing
from app.contract import jst_today
from app.repo import FIXTURE_PATH, FixtureRepository


def thursday() -> str:
    d = jst_today() + timedelta(days=1)
    while d.isoweekday() != 4:
        d += timedelta(days=1)
    return d.isoformat()


BODY = {"trip_date": thursday(), "duration": "full", "start_point": "namba", "budget": "mid",
        "companion": "solo", "themes": ["sight", "food"], "lesser_known": "mid"}


def make_services(label="fake"):
    return pipeline.Services(repo=FixtureRepository(FIXTURE_PATH), llm=llm.PromptFakeLLM(),
                             model=llm.MODELS["haiku"], llm_label=label)


@pytest.fixture
def svc():
    return make_services()


@pytest.fixture
def client(svc):
    main.app.dependency_overrides[main.get_services] = lambda: svc
    yield TestClient(main.app)
    main.app.dependency_overrides.clear()


def parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if not line.startswith(":"))
        if "data" in fields:
            events.append((fields.get("event"), json.loads(fields["data"])))
    return events


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json() == {"ok": True}


def test_cities_lists_osaka_with_start_points(client):
    r = client.get("/api/cities")
    assert r.status_code == 200
    (osaka,) = r.json()
    assert osaka["code"] == "osaka" and osaka["name_ko"] == "오사카"
    assert set(osaka["start_points"]) == {"namba", "umeda"}
    assert set(osaka["bbox"]) == {"min_lat", "max_lat", "min_lng", "max_lng"}


def test_stream_runs_real_pipeline_in_order(client, svc):
    r = client.post("/api/routes", json=BODY)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(r.text)
    names = [e for e, _ in events]
    assert names[0] == "accepted" and names[-1] == "done"
    assert all(e == d["type"] for e, d in events)  # SSE 이름 = 판별 필드
    assert names.index("stage") < names.index("place") < names.index("route") < names.index("intro")
    assert [d["name"] for e, d in events if e == "stage"] == [
        "filtering", "selecting", "routing", "writing"]  # D-068: checking 안 보냄
    assert names.count("place") >= 5
    rec_id = events[0][1]["rec_id"]
    assert events[-1][1] == {"type": "done", "rec_id": rec_id, "fallback": False, "note_unused": False,
                              "relaxed": [], "must_visit_closed": [],
                              "must_visit_unmatched": [],
                              "applied_note_tags": []}  # P2: 완화 없으면 빈 목록, P4: 꼭 갈 곳 안내 없음, D-080: note 없음
    assert svc.repo.rec_logs[-1]["id"] == rec_id


def test_stream_route_event_has_walk_polylines_or_estimate_badge_link(client):
    """FakeLLM + 가짜 Routes로 route 이벤트(구간별 도보 폴리라인 또는 추정 + 대중교통 링크)까지 내고 done."""
    events = parse_sse(client.post("/api/routes", json=BODY).text)
    (route,) = [d for e, d in events if e == "route"]
    assert route["legs"][0]["from"] == "start"
    assert [leg["to"] for leg in route["legs"]] == route["order"]
    for leg in route["legs"]:
        if leg["mode"] == "walk":
            assert leg["polyline"] and leg["estimated"] is False
        else:
            assert leg["estimated"] is True and "travelmode=transit" in leg["maps_url"]
    assert events[-1][0] == "done"


TIME_KEYS = ("timeline", "arrive", "depart", "stay_min", "start_time")


def test_old_request_with_start_time_streams_without_time_fields(client, svc):
    """P1c(D-071 ⑩): 옛 화면이 start_time을 보내도 200, 응답 이벤트·rec_log 조건에 시각·체류가 없다."""
    r = client.post("/api/routes", json={**BODY, "start_time": "10:00"})
    assert r.status_code == 200
    events = parse_sse(r.text)
    assert events[-1][0] == "done"
    for key in TIME_KEYS:
        assert f'"{key}"' not in r.text
    assert not [d for e, d in events if e == "place_removed" and d.get("reason") == "time"]
    rec = svc.repo.rec_logs[-1]
    assert "start_time" not in rec["conditions"]
    assert "stay_min" not in json.dumps(rec["result"])


def test_invalid_request_is_422_with_fixed_code(client):
    r = client.post("/api/routes", json={**BODY, "themes": []})
    assert r.status_code == 422
    assert r.json()["type"] == "error" and r.json()["code"] == "INVALID_REQUEST"
    assert "테마" in r.json()["hint"] and "themes" not in r.json()["hint"]  # 화면에 영어 필드명을 내지 않는다


def test_invalid_request_hint_names_fields_in_korean(client):
    r = client.post("/api/routes", json={**BODY, "trip_date": "2000-01-01", "themes": ["x"], "extra": 1})
    hint = r.json()["hint"]
    assert "여행 날짜" in hint and "테마" in hint
    assert "trip_date" not in hint and "themes" not in hint


def test_note_over_80_chars_is_422_naming_screen_field(client):
    r = client.post("/api/routes", json={**BODY, "note": "가" * 81})
    assert r.status_code == 422 and r.json()["code"] == "INVALID_REQUEST"
    assert r.json()["hint"] == "다시 확인할 항목: 하고 싶은 것"
    assert "가" * 10 not in r.text  # 입력 원문을 되돌려 보내지 않는다


def use_guard(**caps):
    """S5: 일일 상한은 rate_limit 카운터(guard). 시험마다 새 메모리 카운터."""
    from app import guard
    g = guard.Guard(limiter=guard.MemoryLimiter(), **caps)
    main.app.dependency_overrides[main.get_guard] = lambda: g
    return g


def test_daily_cap_is_429_before_stream_only_for_live_model():
    live = make_services(label="claude-haiku-5-5")
    main.app.dependency_overrides[main.get_services] = lambda: live
    use_guard(daily_rec_cap=1)
    try:
        c = TestClient(main.app)
        assert c.post("/api/routes", json=BODY).status_code == 200
        r = c.post("/api/routes", json=BODY)
        assert r.status_code == 429 and r.json()["code"] == "DAILY_CAP"
    finally:
        main.app.dependency_overrides.clear()


def test_daily_cap_holds_even_if_rec_log_save_fails():
    live = make_services(label="claude-haiku-5-5")
    live.repo.save_rec_log = lambda rec: (_ for _ in ()).throw(RuntimeError("db down"))
    main.app.dependency_overrides[main.get_services] = lambda: live
    use_guard(daily_rec_cap=1)
    try:
        c = TestClient(main.app)
        assert c.post("/api/routes", json=BODY).status_code == 200
        assert c.post("/api/routes", json=BODY).status_code == 429
    finally:
        main.app.dependency_overrides.clear()


def test_daily_cap_ignores_runs_without_claude_call():
    live = make_services(label="claude-haiku-5-5")
    main.app.dependency_overrides[main.get_services] = lambda: live
    use_guard(daily_rec_cap=1)
    narrow = {**BODY, "duration": "half", "start_point": "umeda", "themes": ["cafe"], "budget": "low"}
    try:
        c = TestClient(main.app)
        for _ in range(2):  # 후보 부족(Claude 안 부름)은 상한에 세지 않는다
            assert "NOT_ENOUGH_CANDIDATES" in c.post("/api/routes", json=narrow).text
        assert c.post("/api/routes", json=BODY).status_code == 200
    finally:
        main.app.dependency_overrides.clear()


def test_fake_mode_ignores_daily_cap(client):
    use_guard(daily_rec_cap=0)
    assert client.post("/api/routes", json=BODY).status_code == 200


def test_build_services_defaults_to_fixture_and_fakes():
    s = main.build_services({})
    assert isinstance(s.repo, FixtureRepository)
    assert isinstance(s.llm, llm.PromptFakeLLM) and s.llm_label == "fake"
    assert isinstance(s.walker, routing.FakeWalkRouter)


def test_build_services_live_uses_haiku_and_db():
    from app.repo import DbRepository
    s = main.build_services({"LLM_MODE": "live", "DATABASE_URL": "postgresql://x", "GOOGLE_MODE": "live",
                             "GOOGLE_MAPS_SERVER_KEY": "k", "ANTHROPIC_API_KEY": "k"})
    assert isinstance(s.repo, DbRepository) and isinstance(s.llm, llm.AnthropicLLM)
    assert s.model.model_id == "claude-haiku-5-5" and s.llm_label == "claude-haiku-5-5"
    assert not hasattr(s, "status")  # D-068: 추천은 영업 확인을 하지 않는다
    assert isinstance(s.walker, routing.GoogleWalkRouter)


def test_build_services_embed_mode():
    """R1: 기본은 가짜 임베딩, live는 Voyage + 키 필수, 범위 밖 설정은 시작을 막는다."""
    from app import embed
    assert isinstance(main.build_services({}).embedder, embed.FakeEmbedder)
    s = main.build_services({"EMBED_MODE": "live", "VOYAGE_API_KEY": "k", "MMR_LAMBDA": "0.5"})
    assert isinstance(s.embedder, embed.VoyageEmbedder) and s.embedder.model == "voyage-4"
    assert s.embed_settings.mmr_lambda == 0.5
    for bad in ({"EMBED_MODE": "live"}, {"MMR_NOISE": "3"}):
        with pytest.raises(ValueError):
            main.build_services(bad)


def test_cors_allows_only_listed_origins(client):
    ok = client.options("/api/routes", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    bad = client.options("/api/routes", headers={
        "Origin": "https://evil.workers.dev", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in bad.headers


def test_allowed_origins_parsing():
    assert main.parse_origins(" https://a.dev , http://localhost:5173 ,") == [
        "https://a.dev", "http://localhost:5173"]


def test_route_event_over_sse_uses_from():
    from fastapi import FastAPI
    from fastapi.sse import EventSourceResponse
    from app.contract import Leg, RouteEvent
    probe = FastAPI()

    @probe.get("/s", response_class=EventSourceResponse)
    async def s():
        yield main.sse(RouteEvent(order=["a"], legs=[Leg(**{
            "from": "start", "to": "a", "mode": "walk", "minutes": 1,
            "meters": 1, "estimated": False})]))

    (_, data), = parse_sse(TestClient(probe).get("/s").text)
    assert data["legs"][0]["from"] == "start"


def test_cloud_run_requires_allowed_origins():
    with pytest.raises(RuntimeError):
        main.allowed_origins({"K_SERVICE": "api"})
    assert main.allowed_origins({"K_SERVICE": "api", "ALLOWED_ORIGINS": "https://a.dev"}) == ["https://a.dev"]
    assert main.allowed_origins({}) == ["http://localhost:5173"]


class RecordingLLM(llm.PromptFakeLLM):
    """프롬프트를 남기는 가짜(동행 줄 확인용)."""

    def __init__(self) -> None:
        super().__init__()
        self.users: list[str] = []

    def stream(self, model, system, user):
        self.users.append(user)
        return super().stream(model, system, user)


@pytest.mark.parametrize("body, has_companion", [
    ({k: v for k, v in BODY.items() if k != "companion"}, False),  # 메인페이지: 입력 문장 + 동행 기본값 그대로
    ({**BODY, "companion": None}, False),
    (BODY, True),  # 사용자가 직접 고른 동행·예전 화면은 그대로
])
def test_companion_is_optional_and_left_out_of_prompt_when_missing(body, has_companion):
    rec = RecordingLLM()
    s = pipeline.Services(repo=FixtureRepository(FIXTURE_PATH), llm=rec, model=llm.MODELS["haiku"],
                          llm_label="fake")
    main.app.dependency_overrides[main.get_services] = lambda: s
    try:
        r = TestClient(main.app).post("/api/routes", json={**body, "note": "가족과 천천히"})
    finally:
        main.app.dependency_overrides.clear()
    assert r.status_code == 200
    assert parse_sse(r.text)[-1][0] == "done"
    first_line = rec.users[0].splitlines()[0]
    assert ('"companion": "solo"' in first_line) is has_companion
    assert ("companion" in first_line) is has_companion


def test_unknown_range_is_422_naming_screen_field(client):
    r = client.post("/api/routes", json={**BODY, "range": "anywhere"})
    assert r.status_code == 422 and "이동 범위" in r.json()["hint"] and "range" not in r.json()["hint"]


def test_done_carries_relaxed_list(client):
    events = parse_sse(client.post("/api/routes", json={**BODY, "range": "near", "less_walking": True}).text)
    assert events[-1][0] == "done" and isinstance(events[-1][1]["relaxed"], list)


# --- P4 옛 프론트 호환·꼭 갈 곳 검사·장소 검색 ---

def test_old_front_start_point_is_ignored_and_route_has_start(client):
    for sp in ("namba", "umeda"):
        events = parse_sse(client.post("/api/routes", json={**BODY, "start_point": sp}).text)
        assert events[-1][0] == "done"
        (route,) = [d for e, d in events if e == "route"]
        assert set(route["start"]) == {"code", "name_ko", "lat", "lng"}


def test_must_visit_over_three_is_422_naming_screen_field(client):
    r = client.post("/api/routes", json={**BODY, "must_visit": ["pl_fx_01", "pl_fx_02", "pl_fx_03", "pl_fx_04"]})
    assert r.status_code == 422 and "꼭 갈 곳" in r.json()["hint"]


def test_places_search_matches_name_and_area_without_google(client):
    use_guard()
    try:
        r = client.get("/api/places/search", params={"q": "오사카성"})
        assert r.status_code == 200
        items = r.json()
        assert items[0] == {"id": "pl_fx_01", "name_ko": "오사카성", "name_local": "大阪城", "theme": "sight",
                            "area": "주오구"}
        assert [i["id"] for i in client.get("/api/places/search", params={"q": "梅田"}).json()][:1] == ["pl_fx_06"]
        assert len(client.get("/api/places/search", params={"q": "카페", "limit": 3}).json()) == 3
        assert client.get("/api/places/search", params={"q": "없는곳이름"}).json() == []
    finally:
        main.app.dependency_overrides.pop(main.get_guard, None)


@pytest.mark.parametrize("params", [{"q": ""}, {"q": "가" * 51}, {"q": "a", "city": "tokyo"},
                                    {"q": "a", "limit": 11}, {"q": "a", "limit": 0}, {}])
def test_places_search_bad_params_are_422(client, params):
    use_guard()
    try:
        assert client.get("/api/places/search", params=params).status_code == 422
    finally:
        main.app.dependency_overrides.pop(main.get_guard, None)


def test_places_search_is_rate_limited_per_ip(client):
    use_guard(search_ip_cap=2)
    try:
        codes = [client.get("/api/places/search", params={"q": "카페"}).status_code for _ in range(3)]
        assert codes == [200, 200, 429]
        assert client.get("/api/places/search", params={"q": "카페"}).json()["code"] == "RATE_LIMITED"
    finally:
        main.app.dependency_overrides.pop(main.get_guard, None)
