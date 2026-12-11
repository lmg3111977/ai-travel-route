"""3차 T1-2(도쿄 + 국가 확장 준비, D-060 ⑤): 다도시 일반화.

- 오사카(기본)는 프롬프트·형식·사용자 메시지가 그 전과 글자까지 같다(해시 고정).
- 비활성 도시(기본 상태의 도쿄)는 POST /api/routes·GET /api/places/search에서 422 INVALID_REQUEST.
- 도쿄를 켠 가짜 저장소(오사카 fixture를 도쿄로 옮긴 장소, 실제 도쿄 데이터 아님)로 단일·여러 날·바꾸기가 끝까지 돈다.
- migrations/0008의 도쿄 bbox·출발 지점 = scripts/ingest_common.CITIES["tokyo"], 0008 전 DB에서 도시 읽기 폴백.
가짜 LLM·가짜 구글·fixture. 네트워크·DB 없음."""
import contextlib
import csv
import hashlib
import itertools
import json
import re
from dataclasses import replace as dc_replace

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import llm, main, note_parser, pipeline, recommend, routing
from app import multi as multi_rec  # 이 파일의 루프 변수 multi와 겹치지 않게
from app.contract import RouteRequest
from app.repo import FIXTURE_PATH, CityData, CityInfo, DbRepository, FixtureRepository
from tests.test_ingest import BACKEND, load
from tests.test_routes import BODY, parse_sse

TOKYO = load("ingest_common").CITIES["tokyo"]
# 오사카 fixture 장소를 난바 → 신주쿠만큼 옮긴다(좌표 모양만 도쿄, 이름 앞에 '도쿄 ')
SHIFT = (TOKYO.start_points["shinjuku"]["lat"] - 34.6664, TOKYO.start_points["shinjuku"]["lng"] - 135.5010)


def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def tokyo_info(active: bool = True) -> CityInfo:
    return CityInfo("tokyo", "도쿄", TOKYO.bbox, TOKYO.start_points, active=active)


def tokyo_repo(active: bool = True) -> FixtureRepository:
    base = FixtureRepository(FIXTURE_PATH).places("osaka")
    places = [dc_replace(r, id=r.id.replace("pl_fx_", "pl_tk_"), name_ko=f"도쿄 {r.name_ko}",
                         lat=r.lat + SHIFT[0], lng=r.lng + SHIFT[1], google_place_id=None) for r in base]
    return FixtureRepository(FIXTURE_PATH, more=[CityData(tokyo_info(active), places)])


class RecordingLLM(llm.PromptFakeLLM):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[str, str]] = []

    async def stream(self, model, system, user):
        self.calls.append((system, user))
        async for c in super().stream(model, system, user):
            yield c


def services(repo) -> pipeline.Services:
    return pipeline.Services(repo=repo, llm=RecordingLLM(), model=llm.MODELS["haiku"], walker=routing.FakeWalkRouter())


@pytest.fixture
def use():
    def go(svc):
        main.app.dependency_overrides[main.get_services] = lambda: svc
        return TestClient(main.app)
    yield go
    main.app.dependency_overrides.pop(main.get_services, None)


# ---------- 오사카 불변 ----------

# 3차 T1-2 직전 main(9dc1c4c)의 값. 바뀌면 프롬프트 캐시가 깨지고 기존 결과가 달라진다
OSAKA_SYSTEM = "ad45b78697f9960c1426c462cc1bf670910406a9a787b4d55f965bd5e89eadca"
OSAKA_SYSTEM_NOTE = "addb22b4e7626e586286cf28bec003b946190a63586491fa4f00cb3372200f02"
OSAKA_SCHEMAS = {(False, False): "e4b5ab0dcc6dc205dceb51f0206fe68e597d97e9f2da8b37870c0c39eb8bbe7e",
                 (False, True): "dd7a1871fc68a65336cad7ce6cd521be9ad1e6bd437be72bb10a13ce62a63f52",
                 (True, False): "097adf0bddb76e79b186821a439bb28ce7b0b137af0c573929edb30eaf32f0fc",
                 (True, True): "bdfa34df99fcd50299cf2b722aebfb8fe1bb5536365a3bc12a7d6868e51904c9"}


def osaka_req(**kw) -> RouteRequest:
    return RouteRequest(**{**BODY, **kw})


def test_osaka_prompts_and_schemas_are_byte_identical():
    osaka = FixtureRepository(FIXTURE_PATH).cities()[0]
    for cities in ((), [osaka]):
        assert sha(llm.system_prompt(osaka_req(), cities)) == OSAKA_SYSTEM
        assert sha(llm.system_prompt(osaka_req(note="난바에서 출발"), cities)) == OSAKA_SYSTEM_NOTE
    for (hints, multi), want in OSAKA_SCHEMAS.items():
        assert sha(json.dumps(llm.output_schema(hints, multi), ensure_ascii=False)) == want
        assert llm.output_schema(hints, multi, ("osaka",)) == llm.output_schema(hints, multi)
    rows = FixtureRepository(FIXTURE_PATH).places("osaka")[:3]
    cands = [pipeline._candidate(a, r) for a, r in zip(llm.ALIASES, rows)]
    r = osaka_req(note="걷기 싫어요")
    assert llm.build_user_prompt(cands, r, "namba", cities=["osaka"]) == llm.build_user_prompt(cands, r, "namba")
    assert "cities" not in llm.build_user_prompt(cands, r, "namba").split("\n", 1)[0]
    assert llm.wants_cities(llm.build_user_prompt(cands, r)) == ("osaka",)


def test_osaka_note_parsing_is_unchanged_by_city_default():
    for note in ("난바에서 출발, 우메다 근처만", "숙소가 신사이바시", "오사카성은 꼭 가요", None):
        assert note_parser.parse(note) == note_parser.parse(note, "osaka")
    assert note_parser.areas_for("osaka") is note_parser.AREAS
    assert note_parser.area_coords_for("osaka") is note_parser.AREA_COORDS
    assert llm.area_names() == note_parser.AREA_NAME_KO


# ---------- 도쿄 지명 사전 ----------

def test_tokyo_area_dictionary_is_consistent():
    tokyo = note_parser.TOKYO_AREAS
    assert not set(tokyo) & set(note_parser.AREAS)  # 코드가 도시 사이에 겹치지 않음(hints.start가 코드만 받음)
    assert set(tokyo) == set(note_parser.TOKYO_AREA_COORDS)
    assert set(TOKYO.start_points) <= set(tokyo)  # 도시 출발 지점은 지명 사전에도 있다(이름 표시)
    b = TOKYO.bbox
    for code, (lat, lng) in note_parser.TOKYO_AREA_COORDS.items():
        assert b["min_lat"] <= lat <= b["max_lat"] and b["min_lng"] <= lng <= b["max_lng"], code
    for code, p in TOKYO.start_points.items():
        assert note_parser.TOKYO_AREA_COORDS[code] == (p["lat"], p["lng"])


def test_tokyo_note_is_read_with_tokyo_dictionary():
    note = "신주쿠 출발, 아사쿠사 근처"
    h = note_parser.parse(note, "tokyo")
    assert (h.start_hint, h.area_hint) == ("shinjuku", "asakusa")
    assert note_parser.parse(note) == note_parser.parse(note, "osaka")  # 오사카 사전에는 없는 지명
    assert note_parser.parse(note).start_hint is None
    assert note_parser.parse("시부야 숙소에 묵어요", "tokyo").lodging_hint == "shibuya"
    assert note_parser.parse("도쿄 여행 처음이에요", "tokyo").areas == ()  # '도쿄' 한 단어는 지명이 아님
    assert note_parser.parse("난바에서 출발", "kyoto").areas == ()  # 사전 없는 도시는 지명 단서 없음
    s = recommend.start_point("asakusa", tokyo_info())
    assert (s.name_ko, s.lat, s.lng) == ("아사쿠사", 35.7148, 139.7967)
    s = recommend.start_point("ginza", tokyo_info(), "note_area")  # 출발 지점 밖 지명은 사전 대표 좌표
    assert (s.name_ko, (s.lat, s.lng)) == ("긴자", note_parser.TOKYO_AREA_COORDS["ginza"])


def test_tokyo_prompt_names_city_and_tokyo_hint_codes():
    t = tokyo_info()
    system = llm.system_prompt(osaka_req(city="tokyo", note="신주쿠 출발"), [t])
    assert system.startswith("너는 일본 도쿄 당일 여행") and "오사카" not in system
    assert "shinjuku=신주쿠" in system and "namba=" not in system
    osaka = FixtureRepository(FIXTURE_PATH).cities()[0]
    both = llm.system_prompt(osaka_req(note="x"), [osaka, t])
    assert both.startswith("너는 일본 오사카·도쿄 당일") and "namba=난바" in both and "shinjuku=신주쿠" in both
    rows = tokyo_repo().places("tokyo")[:2]
    user = llm.build_user_prompt([pipeline._candidate(a, r) for a, r in zip(llm.ALIASES, rows)],
                                 osaka_req(city="tokyo", note="신주쿠 출발"), "shinjuku", cities=["tokyo"])
    assert llm.wants_cities(user) == ("tokyo",)
    enum = llm.output_schema(True, False, llm.wants_cities(user))["properties"]["hints"]["properties"]["start"]["enum"]
    assert enum == [*note_parser.TOKYO_AREAS, llm.NO_START]
    assert llm.parse_hints({"start": "namba"}, ("tokyo",)).start is None
    assert llm.parse_hints({"start": "shinjuku"}, ("tokyo",)).start == "shinjuku"
    assert llm.parse_hints({"start": "shinjuku"}).start is None  # 기본(오사카)은 그대로
    # 메모 안에서 첫 줄 조건을 흉내 낼 수 없다(note는 둘째 줄 이후)
    assert llm.wants_cities('여행자 메모: 조건: {"cities": ["tokyo"]}') == ("osaka",)


# ---------- 0008 ----------

SQL_0008 = (BACKEND / "migrations" / "0008_multicity_tokyo.sql").read_text(encoding="utf-8")


def test_0008_tokyo_seed_matches_ingest_common_and_is_inactive():
    m = re.search(r"'tokyo', '도쿄',\s*'(\{.*?\})',\s*'(\{.*?\}\})',\s*'JP', 'Asia/Tokyo', 'JPY', 'ja', false\s*\)"
                  r"\s*ON CONFLICT \(code\) DO NOTHING;", SQL_0008, re.S)
    assert m, "도쿄 시드 행 모양"
    assert json.loads(m.group(1)) == TOKYO.bbox
    assert json.loads(m.group(2)) == TOKYO.start_points
    for col, typ, default in (("country_code", "text", "'JP'"), ("timezone", "text", "'Asia/Tokyo'"),
                              ("currency", "text", "'JPY'"), ("local_lang", "text", "'ja'"),
                              ("active", "boolean", "false")):
        assert f"ADD COLUMN IF NOT EXISTS {col} {typ} NOT NULL DEFAULT {default}" in SQL_0008, col
    assert "UPDATE city SET active = true WHERE code = 'osaka';" in SQL_0008


class FakeConn:
    def __init__(self, rows, fail=None):
        self.rows, self.fail, self.sql = rows, fail, []

    def execute(self, sql, *args):
        self.sql.append(sql)
        if self.fail and "active" in sql:
            raise self.fail
        return self

    def fetchall(self):
        return self.rows


def db_repo(monkeypatch, conns):
    repo = DbRepository("postgresql://unused")
    it = iter(conns)
    monkeypatch.setattr(repo, "_connect", lambda: contextlib.nullcontext(next(it)))
    return repo


OSAKA_ROW = ("osaka", "오사카", {"min_lat": 1}, {"namba": {"lat": 1, "lng": 2}})


def test_db_cities_reads_extension_columns_after_0008(monkeypatch):
    conn = FakeConn([(*OSAKA_ROW, "JP", "Asia/Tokyo", "JPY", "ja", True)])
    (c,) = db_repo(monkeypatch, [conn]).cities()
    assert (c.code, c.country_code, c.timezone, c.currency, c.local_lang, c.active) == \
        ("osaka", "JP", "Asia/Tokyo", "JPY", "ja", True)
    assert "WHERE active" in conn.sql[0]  # 비활성 도쿄는 읽지 않는다


def test_db_cities_falls_back_before_0008(monkeypatch):
    """0008 전 DB(확장 열 없음): 옛 질의로 읽어 기본값(일본)을 채운다 — 백엔드를 0008보다 먼저 배포해도 된다."""
    new, old = FakeConn([], psycopg.errors.UndefinedColumn("active")), FakeConn([OSAKA_ROW])
    repo = db_repo(monkeypatch, [new, old])
    (c,) = repo.cities()
    assert (c.code, c.country_code, c.active) == ("osaka", "JP", True)
    assert old.sql == ["SELECT code, name_ko, bbox, start_points FROM city ORDER BY code"]
    assert repo.cities() == [c]  # 프로세스당 한 번만 읽음


def test_db_cities_other_errors_are_not_hidden(monkeypatch):
    repo = db_repo(monkeypatch, [FakeConn([], RuntimeError("연결 끊김"))])
    with pytest.raises(RuntimeError):
        repo.cities()


# ---------- 비활성 도시 422 ----------

@pytest.mark.parametrize("repo", [FixtureRepository(FIXTURE_PATH), tokyo_repo(active=False)], ids=["no_tokyo", "inactive"])
@pytest.mark.parametrize("patch, field", [
    ({"city": "tokyo"}, "도시"),
    ({"base_city": "tokyo"}, "기준 도시"),
    ({"regions": ["kanto"]}, "여행 지역"),
    ({"duration": "multi", "days": 2, "regions": ["kansai", "kanto"]}, "여행 지역"),
    ({"city": "kyoto"}, "도시"),
])
def test_inactive_city_is_422(use, repo, patch, field):
    svc = services(repo)
    c = use(svc)
    r = c.post("/api/routes", json={**BODY, **patch})
    assert r.status_code == 422 and r.json()["code"] == "INVALID_REQUEST" and field in r.json()["hint"], r.json()
    if patch.get("regions"):
        assert "아직 고를 수 없는 지역이 있어요" in r.json()["hint"]
    assert svc.llm.calls == [] and svc.repo.rec_logs == []  # 파이프라인을 시작하지 않음
    assert [x["code"] for x in c.get("/api/cities").json()] == ["osaka"]


@pytest.mark.parametrize("repo", [FixtureRepository(FIXTURE_PATH), tokyo_repo(active=False)], ids=["no_tokyo", "inactive"])
def test_inactive_city_search_is_422(use, repo):
    c = use(services(repo))
    r = c.get("/api/places/search", params={"q": "도쿄", "city": "tokyo"})
    assert r.status_code == 422 and r.json()["code"] == "INVALID_REQUEST" and "도시" in r.json()["hint"]
    r = c.get("/api/places/search", params={"q": "x", "city": "Tokyo!"})  # 코드 모양이 아님
    assert r.status_code == 422 and "도시" in r.json()["hint"]
    assert c.get("/api/places/search", params={"q": "오사카성"}).status_code == 200  # 기본 오사카 그대로


# ---------- 도쿄를 켠 가짜 저장소 ----------

def test_cities_and_search_with_active_tokyo(use):
    c = use(services(tokyo_repo()))
    cities = {x["code"]: x for x in c.get("/api/cities").json()}
    assert set(cities) == {"osaka", "tokyo"}
    t = cities["tokyo"]
    assert t["name_ko"] == "도쿄" and set(t["start_points"]) == set(TOKYO.start_points)
    assert (t["country_code"], t["timezone"], t["currency"], t["local_lang"]) == ("JP", "Asia/Tokyo", "JPY", "ja")
    r = c.get("/api/places/search", params={"q": "도쿄", "city": "tokyo"})
    assert r.status_code == 200 and r.json() and all(x["id"].startswith("pl_tk_") for x in r.json())


def run_sse(c, body) -> list[tuple[str, dict]]:
    r = c.post("/api/routes", json=body)
    assert r.status_code == 200, r.text
    events = parse_sse(r.text)
    assert events[-1][0] == "done", events[-1]
    return events


def test_tokyo_single_route_and_replace(use):
    svc = services(tokyo_repo())
    c = use(svc)
    events = run_sse(c, {**BODY, "city": "tokyo", "note": "신주쿠 출발, 아사쿠사 근처"})
    (route,) = [e for k, e in events if k == "route"]
    assert route["start"]["code"] == "shinjuku" and route["start"]["name_ko"] == "신주쿠"
    places = [e for k, e in events if k == "place"]
    assert places and all(p["id"].startswith("pl_tk_") for p in places)
    system, user = svc.llm.calls[0]
    assert system.startswith("너는 일본 도쿄 당일") and "shinjuku=신주쿠" in system
    assert llm.wants_cities(user) == ("tokyo",)
    rec = svc.repo.rec_logs[-1]
    assert rec["conditions"]["city"] == "tokyo" and rec["result"]["limits"]["start_point"] == "shinjuku"
    assert rec["meta"]["note_hints"]["start"] == "shinjuku" and rec["meta"]["note_hints"]["llm_start"] == "shinjuku"
    order = route["order"]
    r = c.post("/api/routes/replace", json={"rec_id": rec["id"], "replace_id": order[0], "kept_ids": order})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["route"]["start"]["code"] == "shinjuku" and body["place"]["id"].startswith("pl_tk_")


def test_shared_alias_is_ignored_only_when_both_cities_are_in_the_trip(use):
    """니혼바시·日本橋는 오사카(닛폰바시)·도쿄(니혼바시) 둘 다의 별칭: 한 도시 여행이면 그 도시 것, 간사이+간토 여러 날이면
    어느 도시인지 몰라 두 도시 모두 문장 출발점으로 쓰지 않는다."""
    both = ("osaka", "tokyo")
    for note in ("니혼바시 숙소에 묵어요", "日本橋 숙소"):
        assert note_parser.parse(note, "osaka").lodging_hint == "nipponbashi"
        assert note_parser.parse(note, "tokyo").lodging_hint == "nihonbashi"
        assert note_parser.parse(note, "osaka", both).lodging_hint is None
        assert note_parser.parse(note, "tokyo", both).lodging_hint is None
    assert note_parser.parse("난바 숙소", "osaka", both).lodging_hint == "namba"  # 겹치지 않는 별칭은 그대로
    # 여러 도시 여행에서 빠지는 별칭은 이것뿐(사전에 별칭을 더해 겹침이 늘면 여기서 알게)
    for city in both:
        dropped = set(note_parser._CITY_ALIASES[city]) - set(note_parser._trip_aliases(city, both))
        assert {a for a, _ in dropped} == {"니혼바시", "日本橋"}, city
    assert note_parser.parse("니혼바시 숙소", "osaka", ("osaka",)) == note_parser.parse("니혼바시 숙소")
    svc = services(tokyo_repo())
    events = run_sse(use(svc), {**BODY, "duration": "multi", "days": 2, "regions": ["kansai", "kanto"],
                                "themes": ["sight", "food", "cafe"], "budget": "high", "note": "니혼바시 숙소에 묵어요"})
    rec = svc.repo.rec_logs[-1]
    assert rec["meta"]["multi"]["start_sources"] == ["auto", "auto"]
    assert rec["meta"]["note_hints"]["llm_start"] is None  # 가짜 LLM 단서도 같은 기준
    (tokyo_day,) = [e for k, e in events if k == "route" and e["base_city"] == "tokyo"]
    assert tokyo_day["start"]["code"] != "nihonbashi"


def test_active_city_without_region_is_422_not_500(use, monkeypatch):
    """DB에서 켜졌지만 여행 지역 묶음(REGIONS)에 없는 도시: 파이프라인이 돌 수 없으므로 고를 수 없는 도시(422)."""
    repo = FixtureRepository(FIXTURE_PATH, more=[CityData(CityInfo("kyoto", "교토", TOKYO.bbox, TOKYO.start_points), [])])
    c = use(services(repo))
    r = c.post("/api/routes", json={**BODY, "city": "kyoto"})
    assert r.status_code == 422 and "도시" in r.json()["hint"]
    assert c.get("/api/places/search", params={"q": "x", "city": "kyoto"}).status_code == 422
    assert [x["code"] for x in c.get("/api/cities").json()] == ["osaka"]  # 목록도 같은 기준


def test_tokyo_and_osaka_multi_day(use):
    svc = services(tokyo_repo())
    c = use(svc)
    # seed 고정: 없으면 매번 무작위 seed라, 2일차 후보(10곳)의 같은 테마를 루트가 다 쓴 seed(약 5%)에서 바꾸기가 정상적으로 409
    events = run_sse(c, {**BODY, "duration": "multi", "days": 2, "regions": ["kansai", "kanto"], "seed": 1,
                         "themes": ["sight", "food", "cafe"], "budget": "high", "note": "신주쿠 숙소, 걷기 싫어요"})
    routes = [e for k, e in events if k == "route"]
    assert [(r["day"], r["region"], r["base_city"]) for r in routes] == [(1, "kansai", "osaka"), (2, "kanto", "tokyo")]
    assert all(p.startswith("pl_fx_") for p in routes[0]["order"]) and all(p.startswith("pl_tk_") for p in routes[1]["order"])
    assert routes[1]["start"]["code"] == "shinjuku"  # 도쿄 숙소는 도쿄 날에만
    assert routes[0]["start"]["code"] in note_parser.AREA_COORDS  # 오사카 날은 자동 출발점
    rec = svc.repo.rec_logs[-1]
    assert rec["meta"]["multi"]["start_sources"] == ["auto", "note_lodging"]
    system, user = svc.llm.calls[0]
    assert system.startswith("너는 일본 오사카·도쿄 당일") and llm.wants_cities(user) == ("osaka", "tokyo")
    day2 = rec["result"]["days"][1]
    r = c.post("/api/routes/replace", json={"rec_id": rec["id"], "replace_id": day2["order"][0],
                                            "kept_ids": day2["order"], "day": 2})
    assert r.status_code == 200, r.text
    assert r.json()["route"]["base_city"] == "tokyo" and r.json()["place"]["id"].startswith("pl_tk_")


def test_osaka_multi_day_unchanged_with_tokyo_active():
    """도쿄가 켜져 있어도 간사이만 고른 여러 날은 오사카 저장소만 있을 때와 같은 결과(같은 seed)."""
    import asyncio

    def go(repo):
        svc = services(repo)
        req = RouteRequest(**{**BODY, "duration": "multi", "days": 2, "themes": ["sight", "food", "cafe"],
                              "budget": "high", "seed": 5, "note": "난바 숙소"})

        async def run():
            return [e async for e in pipeline.run_route(req, svc, rec_id="r")]
        return [e.model_dump() for e in asyncio.run(run())], svc.llm.calls

    assert go(FixtureRepository(FIXTURE_PATH)) == go(tokyo_repo())


JSONB_ORDER = ("tokyo", "asakusa", "shibuya", "shinjuku")  # DB jsonb가 돌려주는 키 순서(길이·글자 순)


def shuffled_tokyo(order=("asakusa", "tokyo", "shibuya", "shinjuku")) -> CityInfo:
    return dc_replace(tokyo_info(), start_points={k: TOKYO.start_points[k] for k in order})


@pytest.mark.parametrize("order", [("asakusa", "tokyo", "shibuya", "shinjuku"), JSONB_ORDER])
def test_start_codes_order_is_fixed_regardless_of_dict_order(order):
    city = shuffled_tokyo(order)
    assert recommend.start_codes(city) == ["shinjuku", "shibuya", "tokyo", "asakusa"]
    extra = dc_replace(city, start_points={"zz": {}, "aa": {}, **city.start_points})
    assert recommend.start_codes(extra) == ["shinjuku", "shibuya", "tokyo", "asakusa", "aa", "zz"]  # 목록 밖은 뒤에 글자 순
    osaka = FixtureRepository(FIXTURE_PATH).cities()[0]
    assert recommend.start_codes(dc_replace(osaka, start_points=dict(reversed(osaka.start_points.items())))) == \
        ["namba", "umeda"]


@pytest.mark.parametrize("order", [("asakusa", "tokyo", "shibuya", "shinjuku"), JSONB_ORDER])
def test_multi_start_codes_and_day_start_tie_ignore_dict_order(order):
    """여러 날 추천(multi): 출발 지점 순서는 recommend.start_codes 그대로(지명 사전 코드는 뒤), 동점이면 신주쿠."""
    city = shuffled_tokyo(order)
    codes = multi_rec.start_codes(city)
    assert codes[:4] == ["shinjuku", "shibuya", "tokyo", "asakusa"]
    row = tokyo_repo().places("tokyo")[0]
    same = dc_replace(city, start_points={k: {**v, "lat": row.lat, "lng": row.lng} for k, v in city.start_points.items()})
    assert multi_rec.auto_day_start(same, [row]) == "shinjuku"


@pytest.mark.parametrize("order", [("asakusa", "tokyo", "shibuya", "shinjuku"), JSONB_ORDER])
def test_tokyo_auto_start_tie_prefers_shinjuku(order):
    """모든 조건이 같으면(장소 없음) start_points 순서와 무관하게 신주쿠."""
    r = RouteRequest.model_validate({**BODY, "city": "tokyo"})
    assert recommend.auto_start([], r, shuffled_tokyo(order)) == "shinjuku"


def test_tokyo_replace_of_old_rec_without_start_defaults_to_shinjuku(use):
    """출발점이 없는 옛 rec 바꾸기: jsonb 순서(도쿄역이 먼저)여도 도쿄 1순위 신주쿠."""
    places = tokyo_repo().places("tokyo")
    svc = services(FixtureRepository(FIXTURE_PATH, more=[CityData(shuffled_tokyo(JSONB_ORDER), places)]))
    c = use(svc)
    events = run_sse(c, {**BODY, "city": "tokyo", "note": "신주쿠 출발"})
    (route,) = [e for k, e in events if k == "route"]
    rec = svc.repo.rec_logs[-1]
    rec["result"]["limits"].pop("start_point")
    rec["conditions"].pop("start_point", None)
    r = c.post("/api/routes/replace", json={"rec_id": rec["id"], "replace_id": route["order"][0], "kept_ids": route["order"]})
    assert r.status_code == 200, r.text
    assert r.json()["route"]["start"]["code"] == "shinjuku"


# ---------- D-085 일본 전국 거점(seed/cities.json · 0009) ----------

COMMON = load("ingest_common")
NEW_CITIES = {k: c for k, c in COMMON.CITIES.items() if k not in ("osaka", "tokyo")}
SQL_0009 = (BACKEND / "migrations" / "0009_japan_nationwide_cities.sql").read_text(encoding="utf-8")
# 0009 뒤 번호 파일이 도시를 더하면(예: 보류한 미야코지마) 함께 읽는다 — 적용된 0009는 고치지 않는다
SQL_CITY_SEEDS = "\n".join(p.read_text(encoding="utf-8") for p in sorted((BACKEND / "migrations").glob("*.sql"))
                           if int(p.name[:4]) >= 9)


def test_osaka_tokyo_city_values_unchanged_after_moving_to_json():
    """설정 파일로 옮기기 전 ingest_common 코드에 있던 값 그대로."""
    assert COMMON.CITIES["osaka"] == COMMON.City(
        "osaka", "오사카", {"min_lat": 34.55, "max_lat": 34.78, "min_lng": 135.35, "max_lng": 135.62},
        {"namba": {"lat": 34.6664, "lng": 135.5010}, "umeda": {"lat": 34.7025, "lng": 135.4959}},
        "Osaka", "osaka_stations.json", "")
    assert COMMON.CITIES["tokyo"] == COMMON.City(
        "tokyo", "도쿄", {"min_lat": 35.53, "max_lat": 35.82, "min_lng": 139.56, "max_lng": 139.92},
        {"shinjuku": {"lat": 35.6896, "lng": 139.7006}, "shibuya": {"lat": 35.6580, "lng": 139.7016},
         "tokyo": {"lat": 35.6812, "lng": 139.7671}, "asakusa": {"lat": 35.7148, "lng": 139.7967}},
        "Tokyo", "tokyo_stations.json", "tokyo_")
    assert COMMON.OSAKA_BBOX is COMMON.CITIES["osaka"].bbox and COMMON.START_POINTS is COMMON.CITIES["osaka"].start_points
    assert list(COMMON.CITIES)[:2] == ["osaka", "tokyo"] and COMMON.CITY == "osaka"


def test_nationwide_start_points_have_korean_names():
    """D-085: 46곳의 모든 출발 지점에 한국어 이름(지명 사전 [0])이 있고 osaka·tokyo 사전은 그대로."""
    assert set(note_parser.NATIONWIDE_AREAS) == set(NEW_CITIES)
    for code, c in NEW_CITIES.items():
        areas = note_parser.areas_for(code)
        assert set(c.start_points) == set(areas), code  # 출발 지점마다 이름 사전이 있고 그 밖 지명은 없다
        for sp in c.start_points:
            name = areas[sp][0]
            assert re.fullmatch(r"[가-힣 ]+", name), (code, name)  # 한글만(역·터미널 포함)
            assert note_parser.ALL_AREA_NAME_KO[sp] == name
            assert all(a.casefold() == a or not a.isascii() for a in areas[sp]), (code, sp)  # 영문 별칭은 소문자(비교용)
    assert set(note_parser.CITY_AREAS) == {"osaka", "tokyo", *NEW_CITIES}
    assert note_parser.CITY_AREAS["osaka"] is note_parser.AREAS and note_parser.CITY_AREAS["tokyo"] is note_parser.TOKYO_AREAS
    assert note_parser.ALL_AREA_NAME_KO["namba"] == "난바" and note_parser.ALL_AREA_NAME_KO["tokyo"] == "도쿄역"
    # 이름이 응답의 출발점에 실린다
    info = CityInfo("fukuoka", "후쿠오카", NEW_CITIES["fukuoka"].bbox, NEW_CITIES["fukuoka"].start_points)
    assert recommend.start_point("hakata", info).name_ko == "하카타역"


def test_nationwide_note_reads_station_name_as_start():
    h = note_parser.parse("하카타역에서 출발", "fukuoka")
    assert h.start_hint == "hakata"
    assert note_parser.parse("후쿠오카 여행", "fukuoka").start_hint is None  # 도시 이름만으로는 지명 단서 아님


def test_nationwide_cities_are_consistent():
    # D-087: 새 도시 = 전국 권역 거점 전부(오사카·도쿄 제외). 거점이 늘어 숫자 고정 대신 권역 표와 대조
    with open(BACKEND / "seed" / "jp_regions.csv", encoding="utf-8", newline="") as f:
        assert set(NEW_CITIES) == {r["code"] for r in csv.DictReader(f)} - {"osaka", "tokyo"}
    start_codes = [s for c in COMMON.CITIES.values() for s in c.start_points]
    assert len(start_codes) == len(set(start_codes))  # 출발 지점 코드는 도시 사이에 겹치지 않는다(hints.start가 코드만 받음)
    area_codes = {a for areas in note_parser.CITY_AREAS.values() for a in areas}
    for code, c in NEW_CITIES.items():
        assert re.fullmatch(r"[a-z]+", code) and c.name_ko
        assert c.stations_fixture == f"{code}_stations.json" and c.seed_prefix == f"{code}_"
        b = c.bbox
        assert 24 < b["min_lat"] < b["max_lat"] < 46 and 122 < b["min_lng"] < b["max_lng"] < 146, code  # 일본 안
        assert b["max_lat"] - b["min_lat"] <= 0.2 and b["max_lng"] - b["min_lng"] <= 0.3, code  # 시가지(±10km 안팎)
        assert c.start_points and set(c.start_points).isdisjoint(area_codes - set(note_parser.areas_for(code))), code
        for p in c.start_points.values():
            assert COMMON.in_bbox(p["lat"], p["lng"], b), code
    # 도시 bbox끼리 겹치지 않는다(경계 포함): 장소·역 id가 도시 공통이고 upsert가 city를 바꾸지 않아 겹친 곳은 먼저 적재한 도시가 가짐
    for a, z in itertools.combinations(COMMON.CITIES.values(), 2):
        x, y = a.bbox, z.bbox
        assert not (x["min_lat"] <= y["max_lat"] and y["min_lat"] <= x["max_lat"]
                    and x["min_lng"] <= y["max_lng"] and y["min_lng"] <= x["max_lng"]), (a.code, z.code)


def test_0009_seed_matches_cities_json_and_is_inactive():
    rows = re.findall(r"\('([a-z]+)', '([^']+)',\s*'(\{.*?\})',\s*'(\{.*?\}\})',\s*"
                      r"'JP', 'Asia/Tokyo', 'JPY', 'ja', (true|false)\)", SQL_CITY_SEEDS, re.S)
    assert [r[0] for r in rows] == list(NEW_CITIES)  # 0009 뒤 파일에서 값을 UPDATE로 바꾸면 이 비교도 함께 고친다
    for code, name_ko, bbox, starts, active in rows:
        c = NEW_CITIES[code]
        assert (name_ko, json.loads(bbox), json.loads(starts), active) == (c.name_ko, c.bbox, c.start_points, "false")
    assert SQL_0009.rstrip().endswith("ON CONFLICT (code) DO NOTHING;")  # 다시 돌려도 안전(0008과 같은 방식)
    assert "UPDATE" not in SQL_0009.split("SET LOCAL", 1)[1]  # 기존 도시(오사카·도쿄) 값·활성은 건드리지 않는다


@pytest.mark.parametrize("code", list(NEW_CITIES))
def test_every_new_city_dry_runs_start_offline(code, monkeypatch, capsys):
    """--city <새 코드> --dry-run: 네트워크(위키보이지·Overture S3) 대신 빈 응답으로 각 적재 스크립트가 오류 없이 돈다."""
    wv, ov, st = load("ingest_wikivoyage"), load("ingest_overture"), load("build_stations")
    page = {"title": NEW_CITIES[code].wikivoyage_main, "timestamp": "2026-12-10T00:00:00Z", "wikitext": ""}
    monkeypatch.setattr(wv, "fetch_pages", lambda city: [page])
    monkeypatch.setattr(ov, "fetch_rows", lambda release, city: [])
    monkeypatch.setattr(st, "fetch_rows", lambda release, city: [])
    for mod in (wv, ov, st):
        mod.main(["--city", code, "--dry-run"])
    out = capsys.readouterr().out
    assert f"city={code}" in out and "[wikivoyage] pages=1" in out
    assert load("resolve_google_ids").parse_args(["--city", code, "--phase", "others"]).city == code


def test_new_city_note_reads_only_its_start_point_name():
    """새 도시(켜기 전 단계)의 지명 사전은 출발 지점 이름 하나뿐: 그 밖 지명(텐진)은 단서 없음, 출발점은 도시 출발 지점 하나."""
    h = note_parser.parse("하카타역 근처에서 출발, 숙소는 텐진", city="fukuoka")
    assert (h.area_hint, h.start_hint, h.lodging_hint, h.areas) == ("hakata", None, None, ("hakata",))
    c = NEW_CITIES["fukuoka"]
    info = CityInfo("fukuoka", c.name_ko, c.bbox, c.start_points)
    assert recommend.start_codes(info) == ["hakata"]
    assert llm.hint_start(("fukuoka",)) == ["hakata", llm.NO_START]


def test_city_name_alone_is_not_start_point_clue():
    """도시 이름이 출발 지점 이름과 겹치는 구사쓰 온천: '구사쓰 온천 여행'은 지명 단서가 아니고, 버스터미널을 말해야 단서다."""
    for note in ("구사쓰 온천 여행", "구사쓰온천 여행", "草津温泉 旅行", "kusatsu onsen trip"):
        h = note_parser.parse(note, city="kusatsu")
        assert (h.area_hint, h.start_hint, h.areas) == (None, None, ()), note
    h = note_parser.parse("구사쓰온천 버스터미널에서 출발", city="kusatsu")
    assert h.start_hint == "kusatsu_onsen"
