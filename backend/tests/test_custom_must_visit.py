"""D-081 지도에서 고른 꼭 갈 곳(custom_must_visit, 2-JS안): 계약·단일/여러 날 루트 포함·우리 장소 매칭·도시 범위·
rec_log 저장 금지(D-025·R-02·D-018)·바꾸기(custom_places). 가짜 LLM·가짜 구글·fixture. 네트워크·DB 없음."""
import json

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import llm, main, pipeline, routing
from app.contract import CustomPlaceRef, RouteRequest
from app.repo import FIXTURE_PATH, FixtureRepository
from tests.test_routes import BODY, parse_sse

NEW = {"name": "작은 서점 하나", "lat": 34.671234, "lng": 135.503456, "google_place_id": "ChIJ_test-new_1"}
NEW2 = {"name": "골목 찻집", "lat": 34.693217, "lng": 135.498765}
TOKYO = {"name": "도쿄 타워", "lat": 35.658581, "lng": 139.745433}
SECRETS = ("작은 서점 하나", "골목 찻집", "34.671234", "135.503456", "34.693217", "135.498765", "ChIJ_test-new_1",
           "pl_custom")


@pytest.fixture
def svc():
    return pipeline.Services(repo=FixtureRepository(FIXTURE_PATH), llm=llm.PromptFakeLLM(), model=llm.MODELS["haiku"],
                             walker=routing.FakeWalkRouter())


@pytest.fixture
def client(svc):
    main.app.dependency_overrides[main.get_services] = lambda: svc
    yield TestClient(main.app)
    main.app.dependency_overrides.pop(main.get_services, None)


def recommend(client, svc, **kw):
    events = parse_sse(client.post("/api/routes", json={**BODY, "seed": 3, **kw}).text)
    assert events[-1][0] == "done", events[-1]
    return svc.repo.rec_logs[-1], events


def of(events, kind):
    return [d for e, d in events if e == kind]


def assert_no_leak(rec):
    text = json.dumps(rec, ensure_ascii=False, default=str)
    for s in SECRETS:
        assert s not in text, s


# --- 계약 ---

def test_contract_dedupes_cleans_and_caps_custom_places():
    r = RouteRequest(**{**BODY, "custom_must_visit": [NEW, {**NEW, "name": "다른 이름"}, NEW2]})  # 같은 구글 place id
    assert [c.name for c in r.custom_must_visit] == ["작은 서점 하나", "골목 찻집"]
    r = RouteRequest(**{**BODY, "must_visit": ["pl_fx_01", "pl_fx_02"],
                        "custom_must_visit": [NEW2, {**NEW2, "name": " 골목  찻집 "}]})  # 같은 좌표·이름 → 합쳐서 3곳
    assert len(r.custom_must_visit) == 1
    c = RouteRequest(**{**BODY, "custom_must_visit": [
        {"name": "<b>카페\n​모모</b> https://evil.example", "lat": 34.7, "lng": 135.5, "google_place_id": "  "}]})
    assert c.custom_must_visit[0].name == "b 카페 모모 /b" and c.custom_must_visit[0].google_place_id is None
    assert RouteRequest(**BODY).custom_must_visit == []  # 옛 화면(필드 없음) 그대로


@pytest.mark.parametrize("item", [
    {**NEW, "name": " \n "}, {**NEW, "name": "가" * 61}, {**NEW, "lat": 91}, {**NEW, "lng": -181},
    {**NEW, "lat": float("nan")}, {**NEW, "google_place_id": "bad\nid"}, {"name": "좌표 없음"},
])
def test_contract_rejects_bad_custom_place(item):
    with pytest.raises(ValidationError):
        RouteRequest(**{**BODY, "custom_must_visit": [item]})


def test_custom_ref_id_must_be_a_custom_id():
    assert CustomPlaceRef(id="pl_custom_1", **{k: NEW[k] for k in ("name", "lat", "lng")}).id == "pl_custom_1"
    with pytest.raises(ValidationError):
        CustomPlaceRef(id="pl_fx_01", **{k: NEW[k] for k in ("name", "lat", "lng")})


def test_more_than_three_with_must_visit_is_422_with_hint(client):
    r = client.post("/api/routes", json={**BODY, "must_visit": ["pl_fx_01", "pl_fx_02"],
                                         "custom_must_visit": [NEW, NEW2]})
    assert r.status_code == 422 and r.json()["code"] == "INVALID_REQUEST" and "꼭 갈 곳" in r.json()["hint"]
    r = client.post("/api/routes", json={**BODY, "custom_must_visit": [{**NEW, "name": ""}]})
    assert r.status_code == 422 and "꼭 갈 곳" in r.json()["hint"]


# --- 단일 루트 ---

@pytest.mark.parametrize("duration", ["half", "full"])
def test_custom_place_is_always_in_single_route_with_template_intro(client, svc, duration):
    rec, events = recommend(client, svc, duration=duration, custom_must_visit=[NEW])
    route = of(events, "route")[0]
    assert "pl_custom_1" in route["order"]
    place = next(p for p in of(events, "place") if p["id"] == "pl_custom_1")
    assert (place["name_ko"], place["name_local"], place["lat"], place["lng"], place["google_place_id"],
            place["theme"], place["closed_unknown"]) == (NEW["name"], "", NEW["lat"], NEW["lng"],
                                                         NEW["google_place_id"], BODY["themes"][0], True)
    assert any(leg["to"] == "pl_custom_1" for leg in route["legs"]) and route["start"]
    intro = next(i for i in of(events, "intro") if i["id"] == "pl_custom_1")
    assert intro["basis"] == "template" and NEW["name"] in intro["text"]
    done = of(events, "done")[0]
    assert done["must_visit_unmatched"] == []
    assert_no_leak(rec)
    assert rec["meta"]["must_visit"]["custom"] == 1 and rec["result"]["custom"] == 1
    assert "custom_must_visit" not in rec["conditions"]


def test_same_google_place_id_reuses_our_place(client, svc):
    rec, events = recommend(client, svc, custom_must_visit=[{**NEW, "google_place_id": "FAKE_GP_02"}])
    assert "pl_fx_02" in of(events, "route")[0]["order"]
    assert not any(p["id"].startswith("pl_custom") for p in of(events, "place"))
    assert rec["meta"]["must_visit"]["custom_db"] == 1 and "custom" not in rec["result"]


def test_same_name_within_50m_reuses_our_place(client, svc):
    row = next(r for r in svc.repo.places("osaka") if r.id == "pl_fx_05")
    rec, events = recommend(client, svc, custom_must_visit=[{"name": row.name_ko, "lat": row.lat + 0.0002,
                                                              "lng": row.lng}])
    assert "pl_fx_05" in of(events, "route")[0]["order"]
    far = {"name": row.name_ko, "lat": row.lat + 0.01, "lng": row.lng}  # 1km 떨어진 같은 이름은 다른 곳
    _, events = recommend(client, svc, custom_must_visit=[far])
    assert "pl_custom_1" in of(events, "route")[0]["order"]


def test_far_away_custom_place_is_unmatched_and_others_kept(client, svc):
    rec, events = recommend(client, svc, custom_must_visit=[TOKYO, NEW])
    assert of(events, "done")[0]["must_visit_unmatched"] == [TOKYO["name"]]
    assert "pl_custom_1" in of(events, "route")[0]["order"]
    assert "도쿄" not in json.dumps(rec, ensure_ascii=False, default=str)
    assert rec["meta"]["must_visit"]["unmatched"] == 1


def test_airport_within_margin_is_kept_beyond_leg_cap(client, svc):
    airport = {"name": "간사이 공항", "lat": 34.4347, "lng": 135.2440}
    _, events = recommend(client, svc, custom_must_visit=[airport])
    assert "pl_custom_1" in of(events, "route")[0]["order"]
    assert "leg_cap" in of(events, "done")[0]["relaxed"]


def test_custom_fills_slots_before_note_names_and_is_not_a_note_tag(client, svc):
    _, events = recommend(client, svc, must_visit=["pl_fx_01", "pl_fx_03"], custom_must_visit=[NEW],
                          note="오사카성은 꼭 가고 싶어요")
    done = of(events, "done")[0]
    order = of(events, "route")[0]["order"]
    assert {"pl_fx_01", "pl_fx_03", "pl_custom_1"} <= set(order)
    assert done["must_visit_unmatched"] == []  # 칸이 없어 쓰지 않은 문장 이름은 못 찾은 것이 아님
    assert not any(NEW["name"] in t for t in done["applied_note_tags"])


def test_note_naming_the_map_picked_place_is_not_unmatched(client, svc):
    rec, events = recommend(client, svc, custom_must_visit=[{**NEW, "name": "작은 서점"}], note="작은서점은 꼭 가고 싶어요")
    assert "pl_custom_1" in of(events, "route")[0]["order"]
    assert of(events, "done")[0]["must_visit_unmatched"] == []
    meta = rec["meta"]["must_visit"]
    assert (meta["used"], meta["embedded"], meta["note_names"]) == (1, 0, 1)


@pytest.mark.parametrize("pick", [{**NEW, "name": "도톤보리 글리코 사인"},           # 지도 이름 안에 든 다른 우리 장소
                                  {**TOKYO, "name": "도톤보리"},                     # 도시 밖에서 고른 같은 이름
                                  {**NEW, "name": "도톤보리 골목"}])                 # 문장 이름이 지도 이름의 일부
def test_note_name_found_in_our_places_is_still_added(client, svc, pick):
    _, events = recommend(client, svc, custom_must_visit=[pick], note="도톤보리는 꼭 가고 싶어요")
    assert "pl_fx_02" in of(events, "route")[0]["order"]


def test_out_of_city_pick_also_named_in_note_is_unmatched_once(client, svc):
    _, events = recommend(client, svc, custom_must_visit=[{**TOKYO, "name": "도쿄타워"}], note="도쿄타워는 꼭 가고 싶어요")
    assert of(events, "done")[0]["must_visit_unmatched"] == ["도쿄타워"]


# --- 여러 날 ---

def test_multi_day_has_custom_place_on_exactly_one_day_without_leak(client, svc):
    rec, events = recommend(client, svc, duration="multi", days=3, budget="high", themes=["sight", "food", "cafe"],
                            custom_must_visit=[NEW, NEW2])
    routes = of(events, "route")
    for pid in ("pl_custom_1", "pl_custom_2"):
        assert sum(pid in r["order"] for r in routes) == 1
    assert all(i["basis"] == "template" for i in of(events, "intro") if i["id"].startswith("pl_custom"))
    assert_no_leak(rec)
    assert sum(d["custom"] for d in rec["result"]["days"]) == 2 and rec["meta"]["must_visit"]["custom"] == 2


# --- Claude 프롬프트(구글 데이터 규칙 11번·D-038) ---

class RecordingLLM(llm.PromptFakeLLM):
    """받은 system·user 프롬프트를 남기는 가짜 LLM."""

    def __init__(self) -> None:
        super().__init__()
        self.prompts: list[str] = []

    async def stream(self, model, system, user):
        self.prompts += [system, user]
        async for chunk in super().stream(model, system, user):
            yield chunk


@pytest.mark.parametrize("kw", [{"duration": "full"},
                                {"duration": "multi", "days": 3, "budget": "high", "themes": ["sight", "food", "cafe"]}])
def test_map_picked_name_never_reaches_claude_prompt(client, svc, kw):
    svc.llm = RecordingLLM()
    _, events = recommend(client, svc, custom_must_visit=[NEW, NEW2], **kw)
    assert svc.llm.prompts and pipeline.CUSTOM_PROMPT_NAME in "".join(svc.llm.prompts)
    for item in (NEW, NEW2):
        assert all(item["name"] not in p for p in svc.llm.prompts), item["name"]
    assert {p["name_ko"] for p in of(events, "place") if p["id"].startswith("pl_custom")} == {NEW["name"], NEW2["name"]}


# --- 바꾸기 ---

def ref(pid, item):
    return {"id": pid, **item}


def test_replace_other_place_with_custom_places(client, svc):
    rec, events = recommend(client, svc, custom_must_visit=[NEW])
    order = of(events, "route")[0]["order"]
    target = next(p for p in order if not p.startswith("pl_custom"))
    r = client.post("/api/routes/replace", json={"rec_id": rec["id"], "replace_id": target, "kept_ids": order,
                                                 "custom_places": [ref("pl_custom_1", NEW)]})
    assert r.status_code == 200, r.json()
    assert "pl_custom_1" in r.json()["route"]["order"] and target not in r.json()["route"]["order"]


def test_replace_custom_place_itself_gives_our_candidate(client, svc):
    rec, events = recommend(client, svc, custom_must_visit=[NEW])
    order = of(events, "route")[0]["order"]
    r = client.post("/api/routes/replace", json={"rec_id": rec["id"], "replace_id": "pl_custom_1", "kept_ids": order,
                                                 "custom_places": [ref("pl_custom_1", NEW)]})
    assert r.status_code == 200, r.json()
    body = r.json()
    assert body["place"]["id"] in rec["candidate_ids"] and body["place"]["theme"] == BODY["themes"][0]
    assert "pl_custom_1" not in body["route"]["order"]


@pytest.mark.parametrize("custom_places", [
    [],                                                       # 보내지 않음
    [ref("pl_custom_2", NEW)],                                # 다른 id
    [ref("pl_custom_1", TOKYO)],                              # 도시 범위 밖
])
def test_replace_without_valid_custom_places_is_422(client, svc, custom_places):
    rec, events = recommend(client, svc, custom_must_visit=[NEW])
    order = of(events, "route")[0]["order"]
    target = next(p for p in order if not p.startswith("pl_custom"))
    r = client.post("/api/routes/replace", json={"rec_id": rec["id"], "replace_id": target, "kept_ids": order,
                                                 "custom_places": custom_places})
    assert r.status_code == 422 and r.json()["code"] == "INVALID_REQUEST" and "꼭 갈 곳" in r.json()["hint"]


def test_replace_cannot_add_custom_place_the_rec_never_had(client, svc):
    rec, events = recommend(client, svc)
    order = of(events, "route")[0]["order"]
    r = client.post("/api/routes/replace", json={"rec_id": rec["id"], "replace_id": order[0],
                                                 "kept_ids": [*order[:4], "pl_custom_1"],
                                                 "custom_places": [ref("pl_custom_1", NEW)]})
    assert r.status_code == 422 and "꼭 갈 곳" in r.json()["hint"]


def test_multi_replace_with_custom_on_that_day(client, svc):
    rec, events = recommend(client, svc, duration="multi", days=2, budget="high", themes=["sight", "food", "cafe"],
                            custom_must_visit=[NEW])
    route = next(r for r in of(events, "route") if "pl_custom_1" in r["order"])
    day = rec["result"]["days"][route["day"] - 1]
    for target in route["order"]:  # seed 3: 이 날은 어느 곳을 바꿔도 바꿀 후보가 있다(409 없음)
        r = client.post("/api/routes/replace", json={"rec_id": rec["id"], "replace_id": target,
                                                     "kept_ids": route["order"], "day": route["day"],
                                                     "custom_places": [ref("pl_custom_1", NEW)]})
        assert r.status_code == 200, (target, r.json())
        assert r.json()["place"]["id"] in day["candidates"]
        assert ("pl_custom_1" in r.json()["route"]["order"]) == (target != "pl_custom_1")
