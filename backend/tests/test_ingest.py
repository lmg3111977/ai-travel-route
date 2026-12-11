"""S2a 적재 스크립트 시험: DB·네트워크 없이 손 견본으로 필터·파싱·매핑·upsert SQL을 본다."""
import importlib.util
import re
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
SCRIPTS = BACKEND / "scripts"


def load(name):
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


common = load("ingest_common")
kml = load("import_mymaps_kml")
wv = load("ingest_wikivoyage")
ov = load("ingest_overture")


# ---------- 공통 ----------

def test_bbox_matches_schema_seed():
    sql = (BACKEND / "migrations" / "0001_baseline.sql").read_text(encoding="utf-8")
    b = common.OSAKA_BBOX
    for key in ("min_lat", "max_lat", "min_lng", "max_lng"):
        assert re.search(rf'"{key}"\s*:\s*{b[key]}\b', sql), key


def test_schema_locks_out_data_api_roles():
    """L1: Supabase Data API 롤(anon·authenticated)은 어떤 테이블도 못 쓰게. 서버 롤 postgres는 bypassrls라 영향 없음.
    변경 파일 전부와 적용 기록 표(apply_schema.BOOTSTRAP_SQL)를 함께 본다 — 새 번호 파일의 표도 RLS를 켜야 한다."""
    sql = load("apply_schema").BOOTSTRAP_SQL + "\n".join(
        p.read_text(encoding="utf-8") for p in sorted((BACKEND / "migrations").glob("*.sql")))
    tables = re.findall(r"CREATE TABLE (?:IF NOT EXISTS )?(\w+)", sql)
    assert len(tables) >= 9  # 기준선 8(R5에서 station) + schema_migrations
    for t in tables:
        assert f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;" in sql, t
    roles = "anon, authenticated, service_role"  # service_role도 이 서비스는 쓰지 않는다(키 유출 대비)
    for kind in ("TABLES", "SEQUENCES", "FUNCTIONS"):
        assert f"REVOKE ALL ON ALL {kind} IN SCHEMA public FROM {roles};" in sql, kind
        assert f"ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public REVOKE ALL ON {kind} FROM {roles};" in sql, kind
    assert "ALTER DEFAULT PRIVILEGES FOR ROLE postgres REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;" in sql
    assert "CREATE POLICY" not in sql  # 정책이 없어야 RLS가 Data API 롤을 전부 막는다


def test_in_bbox_edges():
    b = common.OSAKA_BBOX
    assert common.in_bbox(34.6664, 135.5010)          # 난바
    assert not common.in_bbox(35.0116, 135.7681)      # 교토
    assert common.in_bbox(b["min_lat"], b["min_lng"])  # 경계는 안
    assert not common.in_bbox(None, 135.5)


def test_name_norm():
    assert common.name_norm("  Osaka　Castle  ") == "osaka castle"
    assert common.name_norm("ＵＳＪ") == "usj"


def test_place_id_stable_and_prefixed():
    a = common.place_id("wv", "Q12345")
    assert a == common.place_id("wv", "Q12345")
    assert a.startswith("pl_wv_") and a != common.place_id("wv", "Q12346")


# ---------- 내 지도 KML ----------


def _write_n03(path, units):
    """작은 N03 shapefile: units = [(code, pref_name, city, (x0, y0, x1, y1)), ...]."""
    import shapefile
    w = shapefile.Writer(str(path), shapeType=shapefile.POLYGON, encoding="utf-8")
    for f in ("N03_001", "N03_002", "N03_003", "N03_004", "N03_005", "N03_007"):
        w.field(f, "C", 40)
    for code, pref, city, (x0, y0, x1, y1) in units:
        w.poly([[(x0, y0), (x0, y1), (x1, y1), (x1, y0), (x0, y0)]])
        w.record(pref, "", "", city, "", code)
    w.close()
    return path


TOY_UNITS = [("27207", "大阪府", "高槻市", (135.0, 35.0, 135.1, 35.1)),
             ("27321", "大阪府", "豊能町", (135.1, 35.0, 135.2, 35.1))]


def _kml(folders):
    body = "".join(
        f"<Folder><name>{layer}</name>" + "".join(
            f"<Placemark><name>{n}</name><description>버림</description>"
            f"<Point><coordinates>{lng},{lat},0</coordinates></Point></Placemark>" for n, lat, lng in pins)
        + "</Folder>" for layer, pins in folders)
    return ('<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2">'
            f"<Document><name>지도</name>{body}</Document></kml>")


@pytest.fixture
def toy_index():
    import jp_geo   # scripts 경로는 위 load가 sys.path에 넣음(같은 모듈을 적재 스크립트도 import)
    from shapely.geometry import box
    return jp_geo.UnitIndex({code: box(*b) for code, _, _, b in TOY_UNITS})


def test_kml_parse_assigns_units_and_skips_memo_layer(tmp_path, toy_index):
    f = tmp_path / "m.kml"
    f.write_text(_kml([("간사이", [("다카쓰키", 35.05, 135.05), ("다카쓰키 ", 35.05, 135.05),
                                  ("도요노", 35.05, 135.15), ("경계 밖", 35.1 + 0.004, 135.15)]),
                       ("참고사항", [("메모", 35.05, 135.05)])]), encoding="utf-8")
    rows, stats = kml.parse_kml(f, "MID", toy_index, {})
    assert {(r["name_norm"], r["unit_code"]) for r in rows} == {
        ("다카쓰키", "27207"), ("도요노", "27321"), ("경계 밖", "27321")}
    assert stats == {"total": 5, "skipped_layer": 1, "duplicates": 1, "far_duplicates": 0, "snapped": 1,
                     "overridden": 0, "unassigned": 0, "rows": 3}
    r = rows[0]
    assert r["map_id"] == "MID" and r["source_url"] == "https://www.google.com/maps/d/viewer?mid=MID"
    assert "description" not in r


def test_unassigned_pin_fails_with_list(tmp_path, capsys):
    shp = _write_n03(tmp_path / "n03.shp", TOY_UNITS)
    f = tmp_path / "m.kml"
    f.write_text(_kml([("간사이", [("다카쓰키", 35.05, 135.05), ("바다 위 핀", 34.95, 135.05)])]), encoding="utf-8")
    code = kml.main(["--kml", str(f), "--n03", str(shp), "--dry-run",
                     "--overrides", str(tmp_path / "none.csv")])
    out = capsys.readouterr().out
    assert code == 1 and "바다 위 핀" in out and "unassigned=1" in out


def test_override_assigns_unit(tmp_path, toy_index):
    f = tmp_path / "m.kml"
    f.write_text(_kml([("간사이", [("바다 위 핀", 34.95, 135.05)])]), encoding="utf-8")
    rows, stats = kml.parse_kml(f, "MID", toy_index, {("간사이", "바다 위 핀"): "27207"})
    assert rows[0]["unit_code"] == "27207" and stats["overridden"] == 1 and stats["unassigned"] == 0


def test_same_name_far_apart_is_warned(tmp_path, toy_index, capsys):
    f = tmp_path / "m.kml"
    d184 = 184 / 111_320
    f.write_text(_kml([("시코쿠", [("레오마", 35.05, 135.05), ("레오마", 35.05 + d184, 135.05)])]), encoding="utf-8")
    rows, stats = kml.parse_kml(f, "MID", toy_index, {})
    out = capsys.readouterr().out
    assert stats["duplicates"] == 1 and stats["far_duplicates"] == 1 and len(rows) == 1
    assert "레오마" in out and "184" in out


def test_upsert_only_fills_missing_unit_code():
    sql = " ".join(kml.UPSERT_SQL.split())
    assert "DO UPDATE SET unit_code = EXCLUDED.unit_code WHERE mymaps_row.unit_code IS NULL" in sql
    assert "lat = EXCLUDED" not in sql and "lng = EXCLUDED" not in sql
    assert "'pending'" in sql


def test_pins_out_counts_per_unit(tmp_path):
    shp = _write_n03(tmp_path / "n03.shp", TOY_UNITS)
    f = tmp_path / "m.kml"
    f.write_text(_kml([("간사이", [("가", 35.05, 135.05), ("나", 35.06, 135.05), ("다", 35.05, 135.15)])]),
                 encoding="utf-8")
    out = tmp_path / "pins.csv"
    code = kml.main(["--kml", str(f), "--n03", str(shp), "--dry-run", "--pins-out", str(out),
                     "--overrides", str(tmp_path / "none.csv")])
    assert code == 0
    assert out.read_text(encoding="utf-8").splitlines() == ["unit,pins", "27207,2", "27321,1"]


# ---------- 위키보이지 ----------

WIKITEXT = """Intro text.
==See==
* {{see | name=Osaka Science Museum | alt=大阪市立科学館 | lat=34.69124 | long=135.49152 | wikidata=Q875709 | content=Big [[interactive]] center with {{lang|ja|プラネタリウム}}.
}} {{Dead link|date=October 2026}}
* {{see
| name=Museum of Housing | alt={{lang|ja|大阪くらしの今昔館}} ''Konjaku-kan'' | lat= | long=
| content=A ''life-sized'' [[Edo period|Edo]] street.
}}
* {{see | name=Kyoto Day Trip | lat=35.0116 | long=135.7681 | content=Far away.}}
==Do==
* {{do | name=Boat ride | content=Not loaded.}}
==Eat==
* {{eat | name=Okonomi House | lat=34.70 | long=135.50 | wikidata=Q875709 | content=Same Q as museum.}}
* {{listing | type=eat | name=Ramen Spot | content=Noodles.}}
==Drink==
===Cafes===
* {{drink | name=Mado | content=Quiet spot.}}
===Bars===
* {{drink | name=Cafe de Jumpin | content=One of Osaka's bars.}}
* {{drink | name=Blarney Stone | content=Irish pub.}}
===Other===
* {{drink | name=Kissa Sun | content=Old-style kissaten with coffee and toast.}}
* {{drink | name=Night Owl | content=Cocktail bar near the station.}}
"""


@pytest.fixture
def listings():
    return wv.parse_listings(WIKITEXT)


def test_wv_parses_see_eat_drink_only(listings):
    names = [x["name"] for x in listings]
    assert "Boat ride" not in names
    assert names[:3] == ["Osaka Science Museum", "Museum of Housing", "Kyoto Day Trip"]
    assert "Ramen Spot" in names  # {{listing|type=eat}}


def test_wv_fields_and_cleanup(listings):
    m = listings[0]
    assert m["type"] == "see" and m["lat"] == 34.69124 and m["lng"] == 135.49152
    assert m["wikidata"] == "Q875709"
    assert m["content"] == "Big interactive center with プラネタリウム."
    h = listings[1]
    assert h["alt"] == "大阪くらしの今昔館 Konjaku-kan"
    assert h["lat"] is None and h["content"] == "A life-sized Edo street."


@pytest.mark.parametrize("name,section,content,expected", [
    ("Mado", "Cafes", "Quiet spot.", "cafe"),                      # 카페 소제목
    ("Cafe de Jumpin", "Bars", "One of Osaka's bars.", None),      # 술집 소제목 우선
    ("Blarney Stone", "Bars", "Irish pub.", None),
    ("Kissa Sun", "Other", "Old-style kissaten with coffee and toast.", "cafe"),
    ("Night Owl", "Other", "Cocktail bar near the station.", None),
    ("Bean Bar", "Other", "Coffee by day, cocktail bar at night.", None),  # 술 단어가 있으면 제외
])
def test_wv_drink_cafe_rule(name, section, content, expected):
    assert wv.theme_for({"type": "drink", "name": name, "section": section,
                         "content": content}) == expected


def test_wv_theme_see_eat():
    assert wv.theme_for({"type": "see", "name": "x", "section": "", "content": ""}) == "sight"
    assert wv.theme_for({"type": "eat", "name": "x", "section": "", "content": ""}) == "food"


def test_wv_build_rows_keys_bbox_dedupe(listings):
    page = {"title": "Osaka/Kita", "timestamp": "2026-11-22T10:49:41Z"}
    rows, stats = wv.build_rows([(page, listings)])
    by_name = {r["place"]["name_en"]: r for r in rows}
    assert "Kyoto Day Trip" not in by_name          # 좌표가 bbox 밖
    assert "Okonomi House" not in by_name           # 같은 wikidata → 앞의 것만
    assert "Cafe de Jumpin" not in by_name and "Mado" in by_name
    sci = by_name["Osaka Science Museum"]["place"]
    assert sci["wikivoyage_key"] == "Q875709" and sci["wikidata_qid"] == "Q875709"
    assert sci["id"] == common.place_id("wv", "Q875709")
    assert sci["name_ja"] == "大阪市立科学館" and sci["coord_source"] == "wikivoyage"
    assert sci["area"] == "Kita" and sci["theme"] == "sight"
    assert sci["origin"] == "wikivoyage" and sci["in_wikivoyage"] is True
    house = by_name["Museum of Housing"]["place"]
    assert house["wikivoyage_key"] == "https://en.wikivoyage.org/wiki/Osaka/Kita#museum of housing"
    assert house["lat"] is None and house["coord_source"] is None
    text = by_name["Osaka Science Museum"]["text"]
    assert text["license"] == "CC BY-SA 4.0" and text["lang"] == "en"
    assert text["source_url"] == "https://en.wikivoyage.org/wiki/Osaka/Kita"
    assert text["modified"] == "2026-11-22T10:49:41Z"
    assert by_name["Museum of Housing"]["text"]["body"] == "A life-sized Edo street."
    assert stats["out_of_bbox"] == 1 and stats["duplicates"] == 1 and stats["no_theme"] == 3


def test_wv_lesser_known_main_page_see():
    page_main = {"title": "Osaka", "timestamp": "t"}
    page_dist = {"title": "Osaka/Minami", "timestamp": "t"}
    a = {"type": "see", "name": "Castle", "alt": "", "lat": None, "lng": None,
         "wikidata": None, "content": "", "section": "See"}
    b = dict(a, name="Shrine")
    c = dict(a, name="Diner", type="eat")
    rows, _ = wv.build_rows([(page_main, [a, c]), (page_dist, [b])])
    lk = {r["place"]["name_en"]: r["place"]["lesser_known"] for r in rows}
    assert lk == {"Castle": False, "Diner": True, "Shrine": True}


def test_wv_upsert_sql():
    sql = " ".join(wv.UPSERT_PLACE_SQL.split())
    assert "ON CONFLICT (id) DO UPDATE" in sql
    # 좌표는 비었거나 위키보이지 좌표일 때만 갱신(갤러리 장소의 google_cache·Overture 좌표는 덮지 않음)
    assert "WHEN place.coord_source IS NULL OR place.coord_source = 'wikivoyage'" in sql
    assert "RETURNING COALESCE(merged_into, id)" in sql
    for col in ("theme", "active", "wikivoyage_key", "lesser_known"):
        assert f"{col} = EXCLUDED" not in sql, col    # enrich·병합 결과를 덮지 않음
    # enrich_places가 채운 area(근거가 enrich_basis에 있음)는 재적재가 덮지 않음
    assert "WHEN place.enrich_basis ? 'area' THEN place.area" in sql
    tsql = " ".join(wv.UPSERT_TEXT_SQL.split())
    assert "ON CONFLICT (place_id, source, lang) DO UPDATE" in tsql


def test_wv_pages_request_has_generic_user_agent():
    ua = wv.USER_AGENT
    assert "@" not in ua and "ai-travel-route" in ua


# ---------- Overture ----------

def ovrow(gid, name, primary, hierarchy, conf=0.9, brand=None, lat=34.67, lng=135.50,
          datasets=("meta",), n_sources=1):
    return {"id": gid, "name": name, "primary": primary, "hierarchy": list(hierarchy),
            "confidence": conf, "brand": brand, "lat": lat, "lng": lng,
            "datasets": list(datasets), "n_sources": n_sources}


def test_overture_theme_from_taxonomy():
    assert ov.theme_for("coffee_shop", ["food_and_drink", "beverage", "coffee_shop"]) == "cafe"
    assert ov.theme_for("cafe", ["food_and_drink", "cafe"]) == "cafe"
    assert ov.theme_for("ramen_restaurant", ["food_and_drink", "ramen_restaurant"]) == "food"
    assert ov.theme_for("casual_eatery", ["food_and_drink", "restaurant", "casual_eatery"]) == "food"
    assert ov.theme_for("bar", ["food_and_drink", "bar"]) is None
    assert ov.theme_for("hotel", ["lodging", "hotel"]) is None


def test_overture_filter_confidence_chain_bbox():
    rows = [
        ovrow("g1", "喫茶ひかり", "cafe", ["food_and_drink", "cafe"]),
        ovrow("g2", "Low conf", "cafe", ["food_and_drink", "cafe"], conf=0.69),
        ovrow("g3", "Edge conf", "restaurant", ["food_and_drink", "restaurant"], conf=0.7),
        ovrow("g4", "Hotel", "hotel", ["lodging", "hotel"]),
        ovrow("g5", "Kyoto cafe", "cafe", ["food_and_drink", "cafe"], lat=35.01, lng=135.77),
        ovrow("n1", None, "cafe", ["food_and_drink", "cafe"]),  # 이름 없음
        # 체인: 같은 brand 3곳(bbox 안, 분류·confidence와 무관하게 셈)
        ovrow("c1", "Chain A", "coffee_shop", ["food_and_drink", "coffee_shop"], brand="Doutor"),
        ovrow("c2", "Chain B", "coffee_shop", ["food_and_drink", "coffee_shop"], brand="doutor "),
        ovrow("c3", "Chain C", "coffee_shop", ["food_and_drink", "coffee_shop"], brand="Doutor", conf=0.1),
        # 2곳은 체인 아님
        ovrow("d1", "Two A", "ramen_restaurant", ["food_and_drink", "ramen_restaurant"], brand="Menya"),
        ovrow("d2", "Two B", "ramen_restaurant", ["food_and_drink", "ramen_restaurant"], brand="Menya"),
        # bbox 밖 같은 brand는 세지 않음
        ovrow("d3", "Two far", "ramen_restaurant", ["food_and_drink", "ramen_restaurant"],
              brand="Menya", lat=35.01, lng=135.77),
    ]
    kept, stats = ov.filter_rows(rows)
    assert [r["id"] for r in kept] == ["g1", "g3", "d1", "d2"]
    assert stats == {"fetched": 12, "in_bbox": 10, "no_name": 1, "category": 8, "confidence": 6,
                     "chain_excluded": 2, "rows": 4}


def test_overture_place_row():
    p = ov.to_place(ovrow("g1", "喫茶ひかり", "cafe", ["food_and_drink", "cafe"],
                          datasets=["meta", "Foursquare"]))
    assert p["id"] == common.place_id("ov", "g1") and p["gers_id"] == "g1"
    assert p["name_ja"] == "喫茶ひかり" and p["name_en"] is None
    assert p["theme"] == "cafe" and p["coord_source"] == "overture"
    assert p["origin"] == "overture" and p["overture_sources"] == ["Foursquare", "meta"]
    q = ov.to_place(ovrow("g2", "Blue Bottle", "coffee_shop", ["food_and_drink", "coffee_shop"]))
    assert q["name_en"] == "Blue Bottle" and q["name_ja"] is None


def test_overture_upsert_sql():
    sql = " ".join(ov.UPSERT_SQL.split())
    assert "ON CONFLICT (id) DO UPDATE" in sql
    assert "WHEN place.coord_source IS NULL OR place.coord_source = 'overture'" in sql
    for col in ("theme", "active", "gers_id", "lesser_known"):
        assert f"{col} = EXCLUDED" not in sql, col


CAFE = ("cafe", ["food_and_drink", "cafe"])
FOOD = ("restaurant", ["food_and_drink", "restaurant"])
NAMBA = common.START_POINTS["namba"]
UMEDA = common.START_POINTS["umeda"]


def test_start_points_match_schema_seed():
    import json
    sql = (BACKEND / "migrations" / "0001_baseline.sql").read_text(encoding="utf-8")
    seed = re.search(r"'(\{\"namba\".*?\}\})'", sql).group(1)
    assert json.loads(seed) == common.START_POINTS


def test_overture_cap_per_start_point_and_theme(monkeypatch):
    monkeypatch.setattr(ov, "CAP_PER_CELL", 2)
    rows = [
        # 난바 바로 옆 카페 3곳: 출처 수 → confidence → gers_id 순으로 2곳만
        ovrow("c-b", "B", *CAFE, conf=0.8, lat=NAMBA["lat"], lng=NAMBA["lng"], n_sources=2),
        ovrow("c-a", "A", *CAFE, conf=0.8, lat=NAMBA["lat"], lng=NAMBA["lng"], n_sources=2),
        ovrow("c-z", "Z", *CAFE, conf=0.99, lat=NAMBA["lat"], lng=NAMBA["lng"], n_sources=1),
        # 난바 식당 1곳
        ovrow("f-1", "F", *FOOD, lat=NAMBA["lat"], lng=NAMBA["lng"]),
        # 두 출발 지점 사이(둘 다 3km 안) 카페: 우메다 칸에서 뽑혀도 한 번만
        ovrow("c-mid", "Mid", *CAFE, conf=0.95, lat=34.684, lng=135.498, n_sources=3),
        # 3km 밖(두 출발 지점 모두에서)
        ovrow("c-far", "Far", *CAFE, conf=1.0, lat=34.60, lng=135.42, n_sources=5),
    ]
    picked, cells = ov.cap_rows(rows)
    ids = [r["id"] for r in picked]
    assert "c-far" not in ids
    assert ids.count("c-mid") == 1
    assert cells == {"namba/cafe": 2, "namba/food": 1, "umeda/cafe": 1, "umeda/food": 0}
    # 난바 카페 칸 = c-mid(출처 3) 다음 c-a(출처 2, 같은 confidence면 gers_id 순)
    assert set(ids) == {"c-mid", "c-a", "f-1"}


def test_overture_cap_constants():
    assert ov.RADIUS_M == 3000 and ov.CAP_PER_CELL == 15


def test_overture_release_pinned():
    assert ov.parse_args([]).release == ov.RELEASE == "2026-11-18.0"


def _rev(title, text="", ts="t"):
    return {"title": title, "revisions": [{"timestamp": ts, "slots": {"main": {"content": text}}}]}


def test_wv_allpages_continue_collects_every_page(monkeypatch):
    calls = []

    def fake_api(params):
        calls.append(params)
        if params.get("list") == "allpages":
            if "apcontinue" not in params:
                return {"continue": {"apcontinue": "Tokyo/M", "continue": "-||"},
                        "query": {"allpages": [{"title": "Tokyo/Asakusa"}]}}
            return {"query": {"allpages": [{"title": "Tokyo/Shinjuku"}]}}
        return {"query": {"pages": [_rev(t) for t in params["titles"].split("|")]}}

    monkeypatch.setattr(wv, "_api", fake_api)
    pages = wv.fetch_pages("tokyo")
    assert calls[1]["apcontinue"] == "Tokyo/M" and calls[1]["continue"] == "-||"
    assert calls[1]["apprefix"] == "Tokyo/"  # 원래 파라미터 유지
    assert [p["title"] for p in pages] == ["Tokyo", "Tokyo/Asakusa", "Tokyo/Shinjuku"]


def test_wv_revisions_split_into_batches(monkeypatch):
    subs = [f"Tokyo/{i}" for i in range(4)]
    batches = []

    def fake_api(params):
        if params.get("list") == "allpages":
            return {"query": {"allpages": [{"title": t} for t in subs]}}
        titles = params["titles"].split("|")
        batches.append(titles)
        return {"query": {"pages": [_rev(t, text=t) for t in reversed(titles)]}}

    monkeypatch.setattr(wv, "_api", fake_api)
    monkeypatch.setattr(wv, "REV_BATCH", 2)
    pages = wv.fetch_pages("tokyo")
    assert batches == [["Tokyo", "Tokyo/0"], ["Tokyo/1", "Tokyo/2"], ["Tokyo/3"]]
    assert [p["title"] for p in pages] == ["Tokyo"] + subs  # 본 문서 먼저, 중복 없음
    assert all(p["wikitext"] == p["title"] for p in pages)


def test_wv_revisions_continue_fills_missing_content(monkeypatch):
    rv_calls = []

    def fake_api(params):
        if params.get("list") == "allpages":
            return {"query": {"allpages": [{"title": "Tokyo/A"}, {"title": "Tokyo/Gone"}]}}
        rv_calls.append(params)
        if "rvcontinue" not in params:  # 응답 크기 상한: Tokyo/A 본문은 다음 응답으로
            return {"continue": {"rvcontinue": "123|456", "continue": "||"},
                    "query": {"pages": [_rev("Tokyo", "main", "t1"), {"title": "Tokyo/A"},
                                        {"title": "Tokyo/Gone", "missing": True}]}}
        return {"query": {"pages": [{"title": "Tokyo"}, _rev("Tokyo/A", "a", "t2"),
                                    {"title": "Tokyo/Gone", "missing": True}]}}

    monkeypatch.setattr(wv, "_api", fake_api)
    pages = wv.fetch_pages("tokyo")
    assert len(rv_calls) == 2 and rv_calls[1]["rvcontinue"] == "123|456"
    assert pages == [{"title": "Tokyo", "timestamp": "t1", "wikitext": "main"},
                     {"title": "Tokyo/A", "timestamp": "t2", "wikitext": "a"}]


def test_wv_page_without_content_after_continue_is_an_error(monkeypatch):
    def fake_api(params):
        if params.get("list") == "allpages":
            return {"query": {"allpages": [{"title": "Tokyo/A"}]}}
        return {"query": {"pages": [_rev("Tokyo"), {"title": "Tokyo/A"}]}}

    monkeypatch.setattr(wv, "_api", fake_api)
    with pytest.raises(RuntimeError, match="Tokyo/A"):  # 일부만 받은 채 적재하지 않는다
        wv.fetch_pages("tokyo")


def test_wv_title_absent_from_response_is_an_error(monkeypatch):
    def fake_api(params):
        if params.get("list") == "allpages":
            return {"query": {"allpages": [{"title": "Tokyo/A"}]}}
        return {"query": {"pages": [_rev("Tokyo")]}}  # Tokyo/A가 응답에 아예 없음(잘림·정규화)

    monkeypatch.setattr(wv, "_api", fake_api)
    with pytest.raises(RuntimeError, match="Tokyo/A"):
        wv.fetch_pages("tokyo")


def test_wv_missing_main_page_is_an_error(monkeypatch):
    def fake_api(params):
        if params.get("list") == "allpages":
            return {"query": {"allpages": [{"title": "Tokyo/A"}]}}
        return {"query": {"pages": [{"title": "Tokyo", "missing": True}, _rev("Tokyo/A")]}}

    monkeypatch.setattr(wv, "_api", fake_api)
    with pytest.raises(RuntimeError, match="본 문서"):
        wv.fetch_pages("tokyo")


def test_wv_endless_continue_stops_with_error(monkeypatch):
    calls = []

    def fake_api(params):
        calls.append(params)
        return {"continue": {"apcontinue": f"x{len(calls)}", "continue": "-||"}, "query": {"allpages": []}}

    monkeypatch.setattr(wv, "_api", fake_api)
    with pytest.raises(RuntimeError, match="continue"):
        wv.fetch_pages()
    assert len(calls) == wv.MAX_CONTINUE + 1


def test_wv_api_raises_on_error_and_returns_continue(monkeypatch):
    import io
    import json
    body = json.dumps({"continue": {"apcontinue": "x"}, "query": {"allpages": []}}).encode()
    monkeypatch.setattr(wv.urllib.request, "urlopen", lambda req, timeout: io.BytesIO(body))
    assert wv._api({"action": "query"})["continue"] == {"apcontinue": "x"}
    err = json.dumps({"error": {"code": "maxlag"}}).encode()
    monkeypatch.setattr(wv.urllib.request, "urlopen", lambda req, timeout: io.BytesIO(err))
    with pytest.raises(RuntimeError, match="maxlag"):
        wv._api({"action": "query"})


def test_dry_run_flag_parses():
    for mod in (kml, wv, ov):
        assert mod.parse_args(["--dry-run"]).dry_run is True


def test_db_prepare_off_only_for_transaction_pooler():
    from app import db
    assert db.is_transaction_pooler("postgresql://u:p@aws-0-ap-northeast-1.pooler.supabase.com:6543/postgres")
    assert not db.is_transaction_pooler("postgresql://u:p@aws-0-ap-northeast-1.pooler.supabase.com:5432/postgres")


# ---------- 다도시(--city, 3차 T1 준비) ----------

ASAKUSA = (35.7148, 139.7967)      # 센소지
OSAKA_CASTLE = (34.6873, 135.5262)


def test_osaka_city_config_is_the_old_constants():
    c = common.get_city("osaka")
    assert c.bbox is common.OSAKA_BBOX and c.start_points is common.START_POINTS
    assert (c.wikivoyage_main, c.stations_fixture, c.seed_prefix) == ("Osaka", "osaka_stations.json", "")
    for name in ("mymaps_names.csv", "mymaps_manual.csv", "match_decisions.csv", "enrich_places.csv"):
        assert c.seed_path(name) == BACKEND / "seed" / name


def test_tokyo_city_config_and_separate_seed_paths():
    t = common.get_city("tokyo")
    assert t.code == "tokyo" and t.wikivoyage_main == "Tokyo" and t.stations_fixture == "tokyo_stations.json"
    assert t.bbox == {"min_lat": 35.53, "max_lat": 35.82, "min_lng": 139.56, "max_lng": 139.92}
    assert set(t.start_points) == {"shinjuku", "shibuya", "tokyo", "asakusa"}
    assert all(common.in_bbox(p["lat"], p["lng"], t.bbox) for p in t.start_points.values())
    assert t.seed_path("mymaps_names.csv") == BACKEND / "seed" / "tokyo_mymaps_names.csv"
    assert t.seed_path("enrich_places.csv") != common.get_city("osaka").seed_path("enrich_places.csv")


def test_tokyo_bbox_has_sensoji_not_osaka_castle():
    t = common.get_city("tokyo").bbox
    assert common.in_bbox(*ASAKUSA, t) and not common.in_bbox(*OSAKA_CASTLE, t)
    assert common.in_bbox(*OSAKA_CASTLE) and not common.in_bbox(*ASAKUSA)  # 기본은 그대로 오사카


def test_unknown_city_is_rejected():
    with pytest.raises(ValueError, match="seoul"):
        common.get_city("seoul")
    for mod in (wv, ov):   # 내 지도 적재는 전국이라 --city가 없음(D-087)
        assert mod.parse_args([]).city == "osaka"
        assert mod.parse_args(["--city", "tokyo"]).city == "tokyo"
        with pytest.raises(SystemExit):
            mod.parse_args(["--city", "seoul"])


def test_kml_defaults():
    a = kml.parse_args([])
    assert a.kml == kml.DEFAULT_KML and a.map_id == kml.DEFAULT_MAP_ID
    with pytest.raises(SystemExit):
        kml.parse_args(["--city", "tokyo"])     # 전국 적재(D-087)라 도시 고르기 없음


def test_wv_tokyo_rows_use_tokyo_city_and_bbox():
    page = {"title": "Tokyo/Asakusa", "timestamp": "t"}
    base = {"type": "see", "alt": "", "wikidata": None, "content": "", "section": "See"}
    rows, stats = wv.build_rows([(page, [dict(base, name="Sensoji", lat=ASAKUSA[0], lng=ASAKUSA[1]),
                                         dict(base, name="Osaka Castle", lat=OSAKA_CASTLE[0], lng=OSAKA_CASTLE[1])])],
                                city="tokyo")
    assert [r["place"]["name_en"] for r in rows] == ["Sensoji"] and stats["out_of_bbox"] == 1
    p = rows[0]["place"]
    assert p["city"] == "tokyo" and p["area"] == "Asakusa"
    assert wv.build_rows([(page, [dict(base, name="X", lat=None, lng=None)])])[0][0]["place"]["city"] == "osaka"


def test_wv_fetch_pages_uses_city_main_page(monkeypatch):
    calls = []

    def fake_api(params):
        calls.append(params)
        if params.get("list") == "allpages":
            return {"query": {"allpages": [{"title": "Tokyo/Asakusa"}]}}
        pages = [{"title": t, "revisions": [{"timestamp": "t", "slots": {"main": {"content": ""}}}]}
                 for t in params["titles"].split("|")]
        return {"query": {"pages": pages[::-1]}}

    monkeypatch.setattr(wv, "_api", fake_api)
    pages = wv.fetch_pages("tokyo")
    assert calls[0]["apprefix"] == "Tokyo/" and calls[1]["titles"] == "Tokyo|Tokyo/Asakusa"
    assert [p["title"] for p in pages] == ["Tokyo", "Tokyo/Asakusa"]  # 본 문서 먼저
    calls.clear()
    wv.fetch_pages()
    assert calls[0]["apprefix"] == "Osaka/"


def test_overture_tokyo_filter_cap_and_city(monkeypatch):
    monkeypatch.setattr(ov, "CAP_PER_CELL", 1)
    sp = common.get_city("tokyo").start_points
    rows = [ovrow(f"c-{k}-{i}", f"C{k}{i}", *CAFE, lat=p["lat"], lng=p["lng"], n_sources=i)
            for k, p in sp.items() for i in (1, 2)]
    rows.append(ovrow("osaka", "O", *CAFE, lat=NAMBA["lat"], lng=NAMBA["lng"]))
    kept, stats = ov.filter_rows(rows, "tokyo")
    assert stats["in_bbox"] == 8 and "osaka" not in [r["id"] for r in kept]
    picked, cells = ov.cap_rows(kept, "tokyo")
    assert set(cells) == {f"{k}/{t}" for k in sp for t in ("cafe", "food")}
    assert all(n <= 1 for n in cells.values())
    # 시부야·신주쿠는 3km 안이라 서로의 칸에도 들어가지만 각 칸은 상한 1곳, 고른 행은 한 번씩만
    assert len({r["id"] for r in picked}) == len(picked)
    assert {ov.to_place(r, "tokyo")["city"] for r in picked} == {"tokyo"}
    assert ov.to_place(picked[0])["city"] == "osaka"
    assert ov.filter_rows(rows)[1]["in_bbox"] == 1  # 기본(오사카)은 난바 1곳만
