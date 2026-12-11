"""전국 권역(D-087) 시험: 행정경계 단위·권역 모델·적재 스크립트를 DB·네트워크 없이 작은 세계로 본다."""
import csv as _csv
import importlib.util
import json as _json
import sys
from pathlib import Path

import pytest
from shapely import STRtree
from shapely.geometry import LineString, box

BACKEND = Path(__file__).resolve().parent.parent
SCRIPTS = BACKEND / "scripts"
SEED = BACKEND / "seed"
MIGRATIONS = BACKEND / "migrations"


def load(name):
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod          # dataclass가 자기 모듈을 찾음(같은 이름으로 import하는 스크립트와 한 모듈)
    spec.loader.exec_module(mod)
    return mod


jp_geo = load("jp_geo")

M_PER_DEG_LAT = 111_320


# ---------- 작업 2: 단위 ----------

def test_unit_code_rules():
    d = {(27, "大阪市"): "27100"}
    assert jp_geo.unit_code_for("27102", 27, "大阪市", "北区", d) == "27100"   # 정령시 구 → 시
    assert jp_geo.unit_code_for("13101", 13, "千代田区", None, d) == "13100"   # 23구 → 하나
    assert jp_geo.unit_code_for(None, 1, "", None, d) is None                  # 소속 미정지
    assert jp_geo.unit_code_for("12000", 12, "所属未定地", None, d) is None    # 소속 미정지(현 코드만 붙음)
    assert jp_geo.unit_code_for("01695", 1, "色丹村", None, d) is None         # 북방영토
    assert jp_geo.unit_code_for("27207", 27, "高槻市", None, d) == "27207"


def _row(code, pref, city, ward, geom, gun=None):
    return jp_geo.N03Row(code=code, pref_code=pref, gun_ja=gun, city_ja=city, ward_ja=ward, geom=geom)


def test_merge_units_joins_wards_and_23ku():
    d = {(27, "大阪市"): "27100"}
    rows = [
        _row("27127", 27, "大阪市", "北区", box(135.0, 34.6, 135.1, 34.7)),
        _row("27128", 27, "大阪市", "中央区", box(135.1, 34.6, 135.2, 34.7)),
        _row("13101", 13, "千代田区", None, box(139.7, 35.6, 139.8, 35.7)),
        _row("13102", 13, "中央区", None, box(139.8, 35.6, 139.9, 35.7)),
        _row("27321", 27, "豊能町", None, box(135.4, 34.9, 135.5, 35.0), gun="豊能郡"),
        _row(None, 1, "", None, box(140.0, 40.0, 140.1, 40.1)),
        _row("01695", 1, "色丹村", None, box(146.0, 43.8, 146.1, 43.9)),
    ]
    units = jp_geo.merge_units(rows, d)
    assert set(units) == {"27100", "13100", "27321"}
    osaka = units["27100"]
    assert osaka.name_ja == "大阪市" and osaka.pref_code == 27
    assert osaka.geom.area == pytest.approx(0.02)
    assert units["13100"].geom.area == pytest.approx(0.02)
    assert units["27321"].gun_ja == "豊能郡" and units["27100"].gun_ja is None


def test_unit_at_inside_snap_and_far():
    idx = jp_geo.UnitIndex({"A": box(135.0, 35.0, 135.1, 35.1)})
    assert idx.unit_at(35.05, 135.05) == "A"
    lat_500m_out = 35.1 + 500 / M_PER_DEG_LAT
    assert idx.unit_at(lat_500m_out, 135.05) == "A"                    # snap 1000 m 안
    assert idx.unit_at(35.1 + 5000 / M_PER_DEG_LAT, 135.05) is None    # 5 km 밖
    assert idx.unit_at(lat_500m_out, 135.05, snap_m=100) is None


def test_landmasses_islands_and_tolerance():
    gap = 50 / M_PER_DEG_LAT                 # 위도 방향 50 m 틈
    far = 5000 / M_PER_DEG_LAT
    shapes = {
        "13100": box(139.7, 35.6, 139.8, 35.68),          # 앵커(도쿄역) 든 단위
        "11100": box(139.7, 35.68 + gap, 139.8, 35.8),     # 50 m 틈 → 같은 덩이
        "13361": box(139.7, 35.8 + far, 139.8, 35.9 + far),  # 5 km 떨어진 섬
        "13362": box(139.8, 35.8 + far, 139.9, 35.9 + far),  # 그 섬에 붙은 다른 단위
    }
    rep = {c: (g.representative_point().y, g.representative_point().x) for c, g in shapes.items()}
    lm = jp_geo.landmasses(shapes, rep, anchors={"honshu": (35.6812, 139.7671)})
    assert lm["13100"] == "honshu" and lm["11100"] == "honshu"
    assert lm["13361"] == "L13361" and lm["13362"] == "L13361"


def test_size_band():
    assert [jp_geo.size_band(k, p) for k, p in [("designated", 700_000), ("special_wards", 9_000_000),
            ("core", 150_000), ("city", 250_000), ("city", 60_000), ("city", 30_000), ("town", 20_000),
            ("city", None)]] == ["metro", "metro", "large", "large", "mid", "small", "town", "small"]


def test_has_station_with_line_stations():
    a = box(135.0, 35.0, 135.1, 35.1)
    b = box(135.1, 35.0, 135.2, 35.1)
    c = box(136.0, 35.0, 136.1, 35.1)
    lines = [LineString([(135.04, 35.05), (135.05, 35.05)]),     # a 안
             LineString([(135.099, 35.02), (135.101, 35.02)])]   # a·b 경계에 걸침
    tree = STRtree(lines)
    assert jp_geo.has_station(a, tree) and jp_geo.has_station(b, tree)
    assert not jp_geo.has_station(c, tree)


def test_s12_passengers_drops_abolished_stations(tmp_path):
    import shapefile
    p = tmp_path / "s12.shp"
    w = shapefile.Writer(str(p), shapeType=shapefile.POLYLINE, encoding="utf-8")
    w.field("S12_001", "C", 40)
    for n in range(6, 14):   # 두 해: (006 중복, 007 데이터 유무, 008 비고, 009 승하차), (010~013)
        w.field(f"S12_{n:03d}", "C" if n % 4 == 0 else "N", 11)
    for name, rec in (("살아 있는 역", (1, 1, "", 50, 1, 1, "", 70)),
                      ("자료 없는 해", (1, 1, "", 50, 1, 2, "", 0)),    # 마지막 해 미공표 → 앞 해 값
                      ("폐지 역", (1, 1, "", 40, 3, 4, "廃止", 0))):    # 마지막 해 유무 4 → 0
        w.line([[(135.0, 35.0), (135.01, 35.0)]])
        w.record(name, *rec)
    w.close()
    assert jp_geo.s12_passengers(p) == [70, 50, 0]


# ---------- 작업 4: 보고서 판정 ----------

notes = load("parse_region_notes")


def test_parse_minutes():
    assert notes.parse_minutes("난바 10~15 `[추정]`") == (10, 15)
    assert notes.parse_minutes("15 `[추정]`") == (15, 15)
    assert notes.parse_minutes("능세 전철 환승, 60~85 `[추정]`") == (60, 85)
    assert notes.parse_minutes("0") == (0, 0) and notes.parse_minutes("철도 없음") is None
    assert notes.parse_minutes("산간·버스, 2시간+ [추정]") == (120, 120)
    assert notes.parse_minutes("마쓰에 25분 (jprail)") == (25, 25)


def test_parse_verdict():
    hubs = {"오사카": "osaka", "교토": "kyoto"}
    assert notes.parse_verdict("오사카 근교 A(커버만)", hubs) == ("osaka", "a")
    assert notes.parse_verdict("오사카 근교 B(커버만, 일부)", hubs) == ("osaka", "b")
    assert notes.parse_verdict("오사카 거점", hubs) == ("osaka", "hub")
    assert notes.parse_verdict("묶음 밖", hubs) == (None, "out")
    more = {"나고": "nago", "나고야": "nagoya", "마쓰에": "matsue", "돗토리": "tottori"}
    assert notes.parse_verdict("나고야 묶음·근교 B", more) == ("nagoya", "b")       # 긴 이름 먼저
    assert notes.parse_verdict("마쓰에 묶음 · 근교 A (돗토리 묶음 B 겹침)", more) == ("matsue", "a")


def test_expand_units():
    by = {(27, "豊能町"): "27321", (27, "能勢町"): "27322", (27, "大阪市"): "27100"}
    assert notes.expand_units("豊能郡(豊能町·能勢町)", 27, by) == ["27321", "27322"]
    assert notes.expand_units("大阪市", 27, by) == ["27100"]
    assert notes.expand_units("豊能郡(豊能·能勢)", 27, by) == ["27321", "27322"]        # 町 글자 없는 목록
    assert notes.expand_units("豊能郡", 27, by, {(27, "豊能郡"): ["27321", "27322"]}) == ["27321", "27322"]
    assert notes.expand_units("東京23区", 13, {}) == ["13100"]


def test_circled_hub_legend_and_pref_heading():
    legend = notes.circled_legend("- 판정 표기: ①도쿄 ②요코하마 ③하코네. \"(커버만)\"은")
    assert legend == {"①": "도쿄", "②": "요코하마", "③": "하코네"}
    assert notes.pref_of_heading("### 東京都 (23区 1단위)") == 13
    assert notes.pref_of_heading("### 京都府") == 26
    assert notes.pref_of_heading("### 福岡") == 40
    assert notes.pref_of_heading("### 오키나와현(沖縄県)") == 47
    assert notes.pref_of_heading("### 효고현") == 28
    assert notes.pref_of_heading("### 石狩振興局") == 1


# ---------- 작업 5: 시간 모델·권역 생성 ----------

model = load("region_model")
KM_PER_DEG = 6371.0 * 3.141592653589793 / 180   # 위도 1도(대원 거리)


def _units(pops=(100, 200, 300, 900, 400, 500), island_pop=50, station=True):
    """같은 경도선 위 50 km 간격 U0~U5(혼슈) + 멀리 떨어진 섬 I."""
    out = {}
    for k, p in enumerate(pops):
        out[f"U{k}"] = model.Unit(code=f"U{k}", lat=35.0 + 50 * k / KM_PER_DEG, lng=135.0, landmass="honshu",
                                  has_station=station, population=p * 1000, kind="city", pins=0)
    out["I"] = model.Unit(code="I", lat=30.0, lng=130.0, landmass="L9", has_station=True,
                          population=island_pop * 1000, kind="town", pins=0)
    return out


def _hub_at(units):
    def hub_point_of(code):
        u = units[code]
        return model.Hub(city="", unit=code, lat=u.lat, lng=u.lng, point_name=code, point_source="office")
    return hub_point_of


def _name(code):   # 단위마다 다른 영어 이름(숫자는 코드에서 빠지므로 글자로)
    return ("Unit" + "".join(chr(97 + int(ch)) if ch.isdigit() else ch for ch in code), "Pref")


def _seed(units, code="U0", city="s0"):
    u = units[code]
    return model.Hub(city=city, unit=code, lat=u.lat, lng=u.lng, point_name="역", point_source="seed")


def _build(units, seeds=None, **kw):
    return model.build(units, seeds or [_seed(units)], model.DEFAULT_MODEL, kw.pop("links", []),
                       _hub_at(units), _name, **kw)


def _primary(res):
    return {m["unit"]: m["region"] for m in res.members if m["is_primary"]}


def test_minutes_same_land_rail_bus():
    rail = model.Unit("R", 35.0 + 78 / KM_PER_DEG, 135.0, "honshu", True, 1, "city", 0)
    bus = model.Unit("B", 35.0 + 44 / KM_PER_DEG, 135.0, "honshu", False, 1, "town", 0)
    hub_u = model.Unit("H", 35.0, 135.0, "honshu", True, 1, "city", 0)
    units = {"R": rail, "B": bus, "H": hub_u}
    hub = model.Hub("h", "H", 35.0, 135.0, "역", "seed")
    assert model.minutes_between(model.DEFAULT_MODEL, hub, rail, units, []) == pytest.approx(90.0, abs=0.01)
    assert model.minutes_between(model.DEFAULT_MODEL, hub, bus, units, []) == pytest.approx(90.0, abs=0.01)
    assert model.minutes_between(model.DEFAULT_MODEL, hub, hub_u, units, []) == 0


def test_minutes_via_link_and_unreachable():
    units = _units()
    hub = _seed(units)
    assert model.minutes_between(model.DEFAULT_MODEL, hub, units["I"], units, []) == float("inf")
    link = model.Link("I", "U1", "ferry", 30)                 # 방향 무관
    got = model.minutes_between(model.DEFAULT_MODEL, hub, units["I"], units, [link])
    assert got == pytest.approx(12 + 50 + 30, abs=0.01)       # a + 거점→U1 50 km + 배 30 + 섬 안 0 km


def test_fit_model_recovers_and_falls_back():
    samples = [(d, False, 8 + d / 1.2) for d in range(10, 100, 3)]          # 철도 30개
    samples += [(d, True, 10 + d / 0.5) for d in range(5, 50, 5)]           # 버스 9개
    m, info = model.fit_model(samples)
    assert m.a_rail == pytest.approx(8, abs=0.01) and m.v_rail == pytest.approx(1.2, abs=0.001)
    assert (m.a_bus, m.v_bus) == (model.DEFAULT_MODEL.a_bus, model.DEFAULT_MODEL.v_bus)
    assert info["fallback"] == ["bus"] and info["rail"]["n"] == 30 and info["rail"]["mae"] == pytest.approx(0, abs=1e-6)
    m10, info10 = model.fit_model(samples[:10])
    assert m10 == model.DEFAULT_MODEL and set(info10["fallback"]) == {"rail", "bus"}
    fast = [(d, False, 1 + d / 5) for d in range(10, 100, 3)]                # v=5 → 범위 밖
    assert model.fit_model(fast)[0].v_rail == model.DEFAULT_MODEL.v_rail


def test_build_covers_all_and_terminates():
    units = _units()
    res = _build(units)
    prim = [m["unit"] for m in res.members if m["is_primary"]]
    assert sorted(prim) == sorted(units)                       # 모든 단위 주 권역 정확히 1
    rounds = sorted(r["round"] for r in res.regions)
    assert rounds == list(range(len(rounds))) and rounds[0] == 0
    for r in res.regions:
        core = [m for m in res.members if m["region"] == r["code"] and m["ring"] == "core"]
        assert len(core) == 1 and core[0]["unit"] == r["hub_unit"] and core[0]["minutes"] == 0
    assert res.regions[0]["kind"] == "bundle" and res.regions[0]["hub_score"] is None
    assert res.regions[1]["hub_unit"] == "U3"                  # 덮이지 않은 단위 중 점수 최대


def test_primary_prefers_smaller_minutes_then_bundle():
    units = _units(pops=(100, 200, 900, 300, 400, 500))
    res = _build(units)
    by_code = {r["hub_unit"]: r["code"] for r in res.regions}
    assert by_code["U2"] != "s0"
    assert _primary(res)["U1"] == "s0"                         # s0·U2 둘 다 62분 → 묶음(round 0)
    res2 = _build(units, checks={("U2", "U1"): 40})
    assert _primary(res2)["U1"] == by_code["U2"]               # 시간표 40분이 더 짧음
    row = [m for m in res2.members if m["unit"] == "U1" and m["region"] == by_code["U2"]][0]
    assert (row["minutes"], row["basis"]) == (40, "timetable")


def test_island_without_link_becomes_island_region():
    units = _units()
    res = _build(units)
    isl = [r for r in res.regions if r["hub_unit"] == "I"]
    assert len(isl) == 1 and isl[0]["kind"] == "island"
    assert all(r["kind"] == "new" for r in res.regions if r["round"] > 0 and r["hub_unit"] != "I")


def test_checks_override_model_and_can_uncover():
    units = _units()
    res = _build(units, checks={("U0", "U1"): 95})
    assert "U1" not in {m["unit"] for m in res.members if m["region"] == "s0"}
    assert _primary(res)["U1"] != "s0"


def test_overrides_force_and_never():
    units = _units()
    res = _build(units, overrides={"U5": "force_hub", "U3": "never_hub"})
    hubs = [r["hub_unit"] for r in sorted(res.regions, key=lambda r: r["round"])]
    assert hubs[1] == "U5" and "U3" not in hubs
    only_never = {"U0": units["U0"], "U4": model.Unit("U4", 40.0, 135.0, "honshu", True, 1, "city", 0)}
    res2 = _build(only_never, overrides={"U4": "never_hub"})
    assert [r["hub_unit"] for r in res2.regions] == ["U0", "U4"]          # 금지만 남으면 허용 + 경고
    assert any("never_hub" in w for w in res2.warnings)


def test_rings():
    units = _units()
    res = _build(units, checks={("U0", "U1"): 45, ("U0", "U2"): 46, ("U0", "U3"): 90, ("U0", "U4"): 91})
    s0 = {m["unit"]: m["ring"] for m in res.members if m["region"] == "s0"}
    assert s0 == {"U0": "core", "U1": "a", "U2": "b", "U3": "b"}


def test_todo_reasons():
    units = {"H": model.Unit("H", 35.0, 135.0, "honshu", True, 1, "city", 0),
             "P": model.Unit("P", 35.0 + 68 / KM_PER_DEG, 135.0, "honshu", True, 1, "city", 3),
             "Q": model.Unit("Q", 35.0 - 88 / KM_PER_DEG, 135.0, "honshu", True, 1, "city", 0),
             "I": model.Unit("I", 30.0, 130.0, "L9", True, 1, "town", 0)}
    seed = model.Hub("s0", "H", 35.0, 135.0, "역", "seed")
    res = model.build(units, [seed], model.DEFAULT_MODEL, [model.Link("H", "I", "ferry", 53)], _hub_at(units), _name,
                      report={("s0", "Q"): "a"}, checks={("H", "P"): 70})
    todo = {(t["hub_unit"], t["unit"]): t for t in res.todo}
    assert todo[("H", "P")]["reason"] == "boundary" and todo[("H", "P")]["has_pins"] is True
    assert todo[("H", "P")]["minutes"] == 70 and todo[("H", "P")]["est_min"] == 80
    assert todo[("H", "Q")]["reason"] == "disagree" and todo[("H", "Q")]["est_min"] == 100
    assert todo[("H", "I")]["reason"] == "island" and todo[("H", "I")]["est_min"] == 65
    far = model.build(units, [seed], model.DEFAULT_MODEL, [model.Link("H", "I", "ferry", 200)], _hub_at(units), _name)
    assert ("H", "I") not in {(t["hub_unit"], t["unit"]) for t in far.todo}   # 연결 너머라도 105분 넘으면 대상 아님


def test_fit_samples_drop_far_pairs():
    br = load("build_regions")
    units = {"H": {"rep_lat": "35.0", "rep_lng": "135.0", "landmass": "honshu"},
             "N": {"rep_lat": str(35.0 + 30 / KM_PER_DEG), "rep_lng": "135.0", "landmass": "honshu"},
             "F": {"rep_lat": str(35.0 + 70 / KM_PER_DEG), "rep_lng": "135.0", "landmass": "honshu"}}
    seeds = [model.Hub("s0", "H", 35.0, 135.0, "", "")]
    judg = [{"hub_city": "s0", "unit": u, "ring": "b", "min_lo": "40", "min_hi": "50", "bus": "false"} for u in ("N", "F")]
    got = br.fit_samples(judg, seeds, units)
    assert len(got) == 1 and got[0][0] == pytest.approx(30, abs=0.01) and got[0][2] == 45   # 90분 안만 판정된 먼 쌍은 잘림 편향


def test_hub_point_skips_zero_passenger_s12_station():
    br = load("build_regions")
    hp = br.HubPoints.__new__(br.HubPoints)
    sq = box(135.0, 35.0, 135.1, 35.1)
    line = LineString([(135.04, 35.05), (135.05, 35.05)])
    hp.shapes, hp.units = {"U": sq}, {"U": {"rep_lat": "35.05", "rep_lng": "135.05", "name_ja": "U町"}}
    hp.s12, hp.s12_pax, hp.s12_tree = [("폐지", line.representative_point(), line)], [0], STRtree([line])
    hp.n02, hp.n02_tree = [], STRtree([])
    assert (hp("U").point_name, hp("U").point_source) == ("U町役場", "office")


def test_region_code_slug():
    assert model.region_code("Ōita", "Ōita", set()) == "oita"
    assert model.region_code("Kutchan", "Hokkaido", set()) == "kutchan"
    assert model.region_code("Fuchū", "Hiroshima", {"fuchu"}) == "fuchuhiroshima"
    assert model.region_code("Minami-Alps-shi", "Yamanashi", set()) == "minamialps"


def test_frozen_units_keep_primary():
    units = _units()
    frozen = {"U1": ("s0", "b", 62, "model")}
    res = _build(units, checks={("U0", "U1"): 95}, frozen=frozen)
    row = [m for m in res.members if m["unit"] == "U1" and m["is_primary"]]
    assert len(row) == 1 and (row[0]["region"], row[0]["ring"], row[0]["minutes"], row[0]["basis"]) == ("s0", "b", 62, "model")
    assert "U1" not in [r["hub_unit"] for r in res.regions]
    assert any(w.startswith("frozen-over90 U1: s0 95") for w in res.warnings)
    assert any(w.startswith("frozen U1: s0 → ") for w in res.warnings)


# ---------- 작업 7: 권역 만들기 CLI ----------


TOY_BOXES = {   # 코드 → (현 이름, 시정촌 이름, 영어, 인구, bbox(lng0, lat0, lng1, lat1), landmass)
    "27100": ("大阪府", "大阪市", "Osaka", 2_750_000, (135.45, 34.65, 135.55, 34.75), "honshu"),
    "27140": ("大阪府", "堺市", "Sakai", 820_000, (135.45, 34.55, 135.55, 34.65), "honshu"),
    "13100": ("東京都", "特別区部", "", 9_700_000, (139.70, 35.60, 139.85, 35.75), "honshu"),
    "20202": ("長野県", "松本市", "Matsumoto", 240_000, (137.90, 36.20, 138.00, 36.30), "honshu"),
    "47214": ("沖縄県", "宮古島市", "Miyakojima", 53_000, (125.25, 24.75, 125.35, 24.85), "L47214"),
}


def _toy_inputs(tmp_path):
    import shapefile
    seed = tmp_path / "seed"
    seed.mkdir()
    n03 = tmp_path / "n03.shp"
    w = shapefile.Writer(str(n03), shapeType=shapefile.POLYGON, encoding="utf-8")
    for f in ("N03_001", "N03_002", "N03_003", "N03_004", "N03_005", "N03_007"):
        w.field(f, "C", 40)
    for code, (pref, name, _, _, (x0, y0, x1, y1), _) in TOY_BOXES.items():
        w.poly([[(x0, y0), (x0, y1), (x1, y1), (x1, y0), (x0, y0)]])
        w.record(pref, "", "", name, "", code)
    w.close()
    n02 = tmp_path / "n02.shp"
    w = shapefile.Writer(str(n02), shapeType=shapefile.POLYLINE, encoding="utf-8")
    w.field("N02_005", "C", 40)
    for name, (x, y) in {"松本": (137.97, 36.23), "北松本": (137.95, 36.25)}.items():
        w.line([[(x, y), (x + 0.002, y)]])
        w.record(name)
    w.close()
    s12 = tmp_path / "s12.shp"
    w = shapefile.Writer(str(s12), shapeType=shapefile.POLYLINE, encoding="utf-8")
    w.field("S12_001", "C", 40)
    w.field("S12_009", "N", 11)
    for name, (x, y), pax in (("松本", (137.97, 36.23), 20000), ("北松本", (137.95, 36.25), 900)):
        w.line([[(x, y), (x + 0.002, y)]])
        w.record(name, pax)
    w.close()
    with open(seed / "jp_units.csv", "w", encoding="utf-8", newline="") as f:
        wr = _csv.writer(f, lineterminator="\n")
        wr.writerow(["code", "pref_code", "name_ja", "name_en", "gun_ja", "kind", "population", "size_band",
                     "rep_lat", "rep_lng", "rep_source", "has_station", "landmass"])
        for code, (_, name, en, pop, (x0, y0, x1, y1), lm) in TOY_BOXES.items():
            wr.writerow([code, int(code[:2]), name, en, "", "city", pop, "large", (y0 + y1) / 2, (x0 + x1) / 2,
                         "wikidata", "true", lm])
    (seed / "jp_unit_pins.csv").write_text("unit,pins\n27140,3\n20202,1\n", encoding="utf-8")
    (seed / "jp_report_judgments.csv").write_text("unit,hub_city,ring,min_lo,min_hi,bus,source\n", encoding="utf-8")
    (seed / "jp_links.csv").write_text("unit_a,unit_b,mode,minutes,source_url,checked_on,note\n", encoding="utf-8")
    (seed / "jp_hub_overrides.csv").write_text("unit,action,reason\n", encoding="utf-8")
    cities = {"cities": {
        "osaka": {"name_ko": "오사카", "start_points": {"namba": {"lat": 34.6664, "lng": 135.501},
                                                       "umeda": {"lat": 34.7025, "lng": 135.4959}}},
        "tokyo": {"name_ko": "도쿄", "start_points": {"shinjuku": {"lat": 35.6896, "lng": 139.7006},
                                                     "tokyo": {"lat": 35.6812, "lng": 139.7671}}}}}
    (seed / "cities.json").write_text(_json.dumps(cities, ensure_ascii=False), encoding="utf-8")
    return ["--seed-dir", str(seed), "--n03", str(n03), "--n02", str(n02), "--s12", str(s12),
            "--map-out", str(tmp_path / "map.html")], seed


def _read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(_csv.DictReader(f))


def test_build_regions_cli_on_toy_inputs(tmp_path, capsys):
    br = load("build_regions")
    argv, seed = _toy_inputs(tmp_path)
    assert br.main(argv) == 0
    regions = {r["code"]: r for r in _read(seed / "jp_regions.csv")}
    members = _read(seed / "jp_region_units.csv")
    assert (seed / "jp_time_checks.csv").exists() and (seed / "jp_time_model.json").exists()
    assert (tmp_path / "map.html").read_text(encoding="utf-8").startswith("<!doctype html>")
    prim = [m["unit"] for m in members if m["is_primary"] == "true"]
    assert sorted(prim) == sorted(TOY_BOXES)
    assert (float(regions["osaka"]["hub_lat"]), float(regions["osaka"]["hub_lng"])) == (34.7025, 135.4959)
    assert (float(regions["tokyo"]["hub_lat"]), float(regions["tokyo"]["hub_lng"])) == (35.6812, 139.7671)
    assert regions["osaka"]["hub_unit"] == "27100" and regions["tokyo"]["hub_unit"] == "13100"
    assert regions["miyakojima"]["hub_point_name_ja"] == "宮古島市役所" and regions["miyakojima"]["kind"] == "bundle"
    mats = regions["matsumoto"]
    assert (mats["kind"], mats["round"], mats["hub_point_source"], mats["hub_point_name_ja"]) == ("new", "1", "s12", "松本駅")
    out = capsys.readouterr().out
    assert "regions=4" in out and "units_without_primary=0" in out and "fit rail" in out


def test_existing_checks_survive_rewrite(tmp_path):
    br = load("build_regions")
    argv, seed = _toy_inputs(tmp_path)
    (seed / "jp_time_checks.csv").write_text(
        "hub_unit,unit,est_min,reason,has_pins,minutes,mode,source_url,checked_on\n"
        "27100,20202,999,boundary,true,300,rail,https://example.jp/t,2026-12-11\n", encoding="utf-8")
    assert br.main(argv) == 0
    rows = {(r["hub_unit"], r["unit"]): r for r in _read(seed / "jp_time_checks.csv")}
    r = rows[("27100", "20202")]
    assert (r["minutes"], r["mode"], r["source_url"], r["checked_on"]) == ("300", "rail", "https://example.jp/t", "2026-12-11")


def test_freeze_pinned_keeps_all_hubs(tmp_path, capsys):
    br = load("build_regions")
    argv, seed = _toy_inputs(tmp_path)
    assert br.main(argv) == 0
    before = {r["code"] for r in _read(seed / "jp_regions.csv")}
    old = [m for m in _read(seed / "jp_region_units.csv") if m["unit"] == "27140" and m["is_primary"] == "true"][0]
    assert old["region"] == "osaka"
    rows = _read(seed / "jp_time_checks.csv")
    rows.append({"hub_unit": "27100", "unit": "27140", "est_min": "", "reason": "boundary", "has_pins": "true",
                 "minutes": "95", "mode": "rail", "source_url": "https://example.jp/x", "checked_on": "2026-12-11"})
    with open(seed / "jp_time_checks.csv", "w", encoding="utf-8", newline="") as f:
        w = _csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    capsys.readouterr()
    assert br.main(argv + ["--freeze-pinned"]) == 0
    after = _read(seed / "jp_regions.csv")
    assert before <= {r["code"] for r in after}                      # 앞 거점 전부 남음
    assert "27140" not in {r["hub_unit"] for r in after}             # 고정 단위는 새 거점이 안 됨
    new = [m for m in _read(seed / "jp_region_units.csv") if m["unit"] == "27140" and m["is_primary"] == "true"][0]
    assert {k: new[k] for k in ("region", "ring", "minutes", "basis")} == {k: old[k] for k in ("region", "ring", "minutes", "basis")}
    assert "frozen-over90 27140: osaka 95" in capsys.readouterr().out


# ---------- 작업 9: 새 거점 city 행·마이그레이션 ----------

def test_hub_bbox_rule_and_clip():
    g = load("gen_hub_cities")
    wide = (134.0, 34.0, 136.0, 36.0)   # 단위 bbox(shapely 순서: min_lng, min_lat, max_lng, max_lat)
    assert g.hub_bbox(35.0, 135.0, wide, False, []) == {"min_lat": 34.95, "max_lat": 35.05, "min_lng": 134.94, "max_lng": 135.06}
    # 단위 bbox와 겹친 부분만, 0.01 경계 값은 그대로(부동소수 오차로 한 칸 더 나가지 않음)
    assert g.hub_bbox(35.0, 135.0, (134.98, 34.99, 135.02, 35.01), False, []) == \
        {"min_lat": 34.99, "max_lat": 35.01, "min_lng": 134.98, "max_lng": 135.02}
    # 지정도시 ±10 km — D-085 삿포로 값과 같음
    assert g.hub_bbox(43.0686, 141.3508, (140.0, 42.0, 142.0, 44.0), True, []) == \
        {"min_lat": 42.97, "max_lat": 43.16, "min_lng": 141.22, "max_lng": 141.48}
    # 앞 도시 bbox와 겹치면 새 도시 쪽 변을 앞 도시 변 바로 바깥(0.01)으로(앞 도시 행은 적용돼 못 고침), 거점점은 안에 남음
    other = {"min_lat": 35.04, "max_lat": 35.2, "min_lng": 134.9, "max_lng": 135.1}
    assert g.hub_bbox(35.0, 135.0, wide, False, [other]) == {"min_lat": 34.95, "max_lat": 35.03, "min_lng": 134.94, "max_lng": 135.06}
    far = {"min_lat": 36.0, "max_lat": 36.1, "min_lng": 134.9, "max_lng": 135.1}
    assert g.hub_bbox(35.0, 135.0, wide, False, [far])["max_lat"] == 35.05
    with pytest.raises(SystemExit):   # 거점점이 앞 도시 bbox 안이면 자를 수 없음
        g.hub_bbox(35.0, 135.0, wide, False, [{"min_lat": 34.9, "max_lat": 35.1, "min_lng": 134.9, "max_lng": 135.1}])


def test_render_sql_matches_0009_format():
    g = load("gen_hub_cities")
    cities = _json.loads((SEED / "cities.json").read_text(encoding="utf-8"))["cities"]
    sql = g.render_sql([("sapporo", cities["sapporo"]), ("hakodate", cities["hakodate"])], header="-- 머리말\n")
    sql0009 = (MIGRATIONS / "0009_japan_nationwide_cities.sql").read_text(encoding="utf-8")
    rows = sql.split("VALUES\n", 1)[1].split("\nON CONFLICT", 1)[0]
    assert rows in sql0009   # 0009와 같은 줄 모양(삿포로·하코다테 두 행 그대로)
    assert sql.startswith("-- 머리말\nSET LOCAL lock_timeout = '5s';\n\nINSERT INTO city (")
    assert sql.rstrip().endswith("ON CONFLICT (code) DO NOTHING;") and "UPDATE" not in sql


def test_city_entry_shape():
    g = load("gen_hub_cities")
    region = {"code": "sasebo", "hub_lat": "33.165432", "hub_lng": "129.724567", "hub_point_name_ja": "佐世保駅",
              "hub_point_source": "s12", "unit_name_ja": "佐世保市", "radius_km": 5,
              "bbox": {"min_lat": 33.12, "max_lat": 33.21, "min_lng": 129.67, "max_lng": 129.78}}
    names = {"name_ko": "사세보", "wikivoyage_main": "Sasebo"}
    e = g.city_entry(region, names)
    assert list(e) == ["name_ko", "bbox", "start_points", "wikivoyage_main", "stations_fixture", "seed_prefix", "source"]
    assert e["start_points"] == {"sasebo": {"lat": 33.1654, "lng": 129.7246}}
    assert (e["stations_fixture"], e["seed_prefix"]) == ("sasebo_stations.json", "sasebo_")
    assert "佐世保駅" in e["source"] and "https://en.wikivoyage.org/wiki/Sasebo" in e["source"]


def test_0010_creates_tables_columns_and_rls():
    sql = (MIGRATIONS / "0010_jp_regions.sql").read_text(encoding="utf-8")
    for s in ("CREATE TABLE IF NOT EXISTS jp_unit", "CREATE TABLE IF NOT EXISTS region ", "CREATE TABLE IF NOT EXISTS region_unit",
              "ON region_unit (unit) WHERE is_primary", "CHECK (code = hub_city)", "SET LOCAL lock_timeout",
              "REVOKE ALL ON jp_unit, region, region_unit FROM anon, authenticated, service_role"):
        assert s in sql
    assert sql.count("ADD COLUMN IF NOT EXISTS unit_code") == 2 and sql.count("ENABLE ROW LEVEL SECURITY") == 3


def test_new_hub_area_words_keep_osaka_brand_keys(monkeypatch):
    """새 거점 출발 지점 이름이 recommend._AREA_WORDS(가게 이름 끝 지명 떼기)에 들어가도 오사카 후보의 brand_key는 그대로."""
    sys.path.insert(0, str(BACKEND))
    from app import note_parser, recommend
    from app.repo import FIXTURE_PATH, FixtureRepository
    with open(SEED / "jp_hub_names.csv", encoding="utf-8", newline="") as f:
        new = {r["code"] for r in _csv.DictReader(f)}
    assert new and new <= set(note_parser.NATIONWIDE_AREAS)
    added = {a.casefold() for c in new for names in note_parser.NATIONWIDE_AREAS[c].values() for a in names}
    rows = FixtureRepository(FIXTURE_PATH).places("osaka")
    now = [recommend.brand_key(r) for r in rows]
    monkeypatch.setattr(recommend, "_AREA_WORDS", recommend._AREA_WORDS - added)
    assert [recommend.brand_key(r) for r in rows] == now


# ---------- 작업 10: 적재·오사카 지문 ----------

class _RecConn:
    """SQL·인자를 기록하는 가짜 연결(트랜잭션 안에서 실행됐는지도 기록)."""

    def __init__(self, rows=None):
        self.log, self.in_tx, self.rows = [], False, rows or {}

    def transaction(self):
        conn = self

        class _Tx:
            def __enter__(self):
                conn.in_tx = True

            def __exit__(self, *a):
                conn.in_tx = False
                return False
        return _Tx()

    def execute(self, sql, params=None):
        self.log.append((" ".join(sql.split()), params, self.in_tx))
        self._last = sql
        return self

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def executemany(self, sql, seq):
        self.log.append((" ".join(sql.split()), list(seq), self.in_tx))

    def fetchall(self):
        for key, rows in self.rows.items():
            if key in self._last:
                return rows
        return []

    def fetchone(self):
        rows = self.fetchall()
        return rows[0] if rows else None


def _lr_inputs():
    units = {c: {"code": c, "pref_code": "27", "name_ja": n, "name_en": "", "gun_ja": "", "kind": "city", "population": "1",
                 "size_band": "small", "rep_lat": "34.7", "rep_lng": "135.5", "has_station": "true", "landmass": "honshu"}
             for c, n in (("27100", "大阪市"), ("27140", "堺市"), ("28100", "神戸市"))}
    regions = [{"code": "osaka", "hub_unit": "27100", "kind": "bundle", "round": "0", "hub_score": ""},
               {"code": "kobe", "hub_unit": "28100", "kind": "new", "round": "1", "hub_score": "5.2"}]
    members = [{"region": "osaka", "unit": "27100", "ring": "core", "minutes": "0", "basis": "model", "is_primary": "true"},
               {"region": "osaka", "unit": "27140", "ring": "a", "minutes": "30", "basis": "timetable", "is_primary": "true"},
               {"region": "osaka", "unit": "28100", "ring": "b", "minutes": "60", "basis": "model", "is_primary": "false"},
               {"region": "kobe", "unit": "28100", "ring": "core", "minutes": "0", "basis": "model", "is_primary": "true"}]
    return units, regions, members


def test_validate_catches_bad_rows():
    lr = load("load_regions")
    units, regions, members = _lr_inputs()
    assert lr.validate(units, regions, members, {"osaka", "kobe"}) == []
    bad = [dict(m) for m in members]
    bad[1]["is_primary"] = "false"                                  # 27140 주 권역 0개
    bad[2]["is_primary"] = "true"                                   # 28100 주 권역 2개
    bad[2]["minutes"] = "91"                                        # 90분 넘음
    bad[0]["ring"] = "a"                                            # 거점 단위인데 core 아님
    msgs = lr.validate(units, regions, bad, {"osaka"})              # kobe city 행 없음
    text = "\n".join(msgs)
    for s in ("27140 주 권역 0", "28100 주 권역 2", "91", "osaka/27100 ring", "kobe city 없음"):
        assert s in text, (s, text)
    msgs = lr.validate(units, regions, members + [{"region": "osaka", "unit": "99999", "ring": "b", "minutes": "70",
                                                   "basis": "model", "is_primary": "false"}], {"osaka", "kobe"})
    assert any("99999" in m for m in msgs)


def test_load_is_one_transaction_and_replaces_members():
    lr = load("load_regions")
    conn = _RecConn()
    out = lr.load(conn, *_lr_inputs())
    assert out == {"units": 3, "regions": 2, "members": 4}
    assert all(tx for _, _, tx in conn.log)                          # 모든 문장이 한 트랜잭션 안
    sqls = [s for s, _, _ in conn.log]
    i_del = next(i for i, s in enumerate(sqls) if s.startswith("DELETE FROM region_unit"))
    i_ins = next(i for i, s in enumerate(sqls) if s.startswith("INSERT INTO region_unit"))
    i_reg = next(i for i, s in enumerate(sqls) if s.startswith("INSERT INTO region "))
    i_unit = next(i for i, s in enumerate(sqls) if s.startswith("INSERT INTO jp_unit"))
    assert i_unit < i_del < i_reg < i_ins
    region_rows = conn.log[i_reg][1]
    assert ("kobe", "kobe", "28100", "new", 1, 5.2) in region_rows and ("osaka", "osaka", "27100", "bundle", 0, None) in region_rows
    assert ("osaka", "27140", "a", 30, "timetable", True) in conn.log[i_ins][1]


def test_backfill_uses_geom_and_gallery_join_not_cache():
    lr = load("load_regions")
    sql = " ".join(lr.BACKFILL_GALLERY_SQL.split())
    assert "mymaps_row" in sql and "place_geo_cache" not in sql
    assert "place_geo_cache" not in " ".join(lr.GEOM_PLACES_SQL.split())

    class _Index:
        def unit_at(self, lat, lng):
            return "27100" if lat < 35 else None
    conn = _RecConn(rows={"hub_city <> p.city": [("osaka", 2)], "ST_Y": [("pl_a", 34.7, 135.5), ("pl_sea", 40.0, 140.0)],
                          "count(*)": [(5,)]})
    out = lr.backfill_places(conn, _Index())
    assert out["geom_assigned"] == 1 and out["geom_unassigned"] == ["pl_sea"] and out["still_null"] == 5
    assert out["city_differs"] == {"osaka": 2}
    upd = next(p for s, p, _ in conn.log if s.startswith("UPDATE place SET unit_code = %s WHERE id = %s"))
    assert upd == [("27100", "pl_a")]


fp_cols = ("active", "theme", "is_community_pick", "lesser_known", "in_wikivoyage", "google_place_id", "geom",
           "coord_source", "origin", "merged_into", "name_ja", "name_en", "name_ko", "area", "price_band",
           "stay_min", "closed_days", "enrich_basis", "embedding", "place_text")


def test_fingerprint_sql_covers_served_columns_only():
    fp = load("osaka_fingerprint")
    s = fp.FINGERPRINT_SQL
    assert "city = 'osaka'" in s and "unit_code" not in s and "updated_at" not in s
    for col in fp_cols:
        assert col in s
    c = fp.CACHE_FINGERPRINT_SQL
    assert "place_geo_cache" in c and "fetched_at" not in c
    assert tuple(fp.COLS) == fp_cols


def _snap(fp, **places):
    """places: id → (덮어쓸 열 값 dict, is_community_pick_value). 기본 해시는 열 이름."""
    out = {"__city__": {"city": "c0"}}
    for pid, (over, pick) in places.items():
        row = {c: f"{pid}-{c}" for c in fp.COLS}
        row.update(over)
        row.update({"cache": f"{pid}-cache", "is_community_pick_value": pick})
        out[pid] = row
    return out


def test_compare_allows_community_mark_only():
    fp = load("osaka_fingerprint")
    base = _snap(fp, p1=({}, "false"), p2=({}, "false"))
    marked = {c: "x" for c in ("is_community_pick", "geom", "coord_source", "lesser_known", "google_place_id", "name_ja")}
    now = _snap(fp, p1=(marked, "true"), p2=({}, "false"))
    r = fp.compare(base, base, now)
    assert (r["same"], len(r["allowed"]), r["unexpected"], r["gone"]) == (1, 1, [], [])
    assert r["allowed"][0][0] == "p1" and set(r["allowed"][0][1]) == set(marked)


def test_compare_flags_unexpected_changes(tmp_path, monkeypatch, capsys):
    fp = load("osaka_fingerprint")
    base = _snap(fp, p1=({}, "false"), p2=({}, "false"), p3=({}, "false"), p4=({}, "false"))
    now = _snap(fp, p1=({"theme": "x"}, "false"), p2=({"geom": "x"}, "false"), p3=({"embedding": "x"}, "false"))
    r = fp.compare(base, base, now)
    assert (len(r["unexpected"]), r["gone"]) == (3, ["p4"])
    fp.write_file(tmp_path / "base.csv", base)
    monkeypatch.setattr(fp, "snapshot", lambda: now)
    assert fp.main(["--compare", str(tmp_path / "base.csv"), "--base", str(tmp_path / "base.csv")]) == 1
    out = capsys.readouterr().out
    assert "unexpected=3" in out and "gone=1" in out and "p1 theme" in out


def test_compare_allows_reembed_after_mark():
    fp = load("osaka_fingerprint")
    base = _snap(fp, p1=({}, "false"))
    before = _snap(fp, p1=({"is_community_pick": "t", "geom": "g"}, "true"))
    now = _snap(fp, p1=({"is_community_pick": "t", "geom": "g", "embedding": "e2"}, "true"))
    r = fp.compare(base, before, now)
    assert [a[0] for a in r["allowed"]] == ["p1"] and r["allowed"][0][1] == ["embedding"] and r["unexpected"] == []


def test_compare_counts_new_places_separately(tmp_path, monkeypatch, capsys):
    fp = load("osaka_fingerprint")
    base = _snap(fp, p1=({}, "false"))
    before = _snap(fp, p1=({}, "false"), n1=({}, "false"))
    now = _snap(fp, p1=({}, "false"), n1=({"theme": "x"}, "false"), n2=({}, "false"))
    r = fp.compare(base, before, now)
    assert (r["same"], r["new"], r["new_changed"], r["unexpected"]) == (1, ["n1", "n2"], ["n1", "n2"], [])
    fp.write_file(tmp_path / "b.csv", base)
    fp.write_file(tmp_path / "a.csv", before)
    monkeypatch.setattr(fp, "snapshot", lambda: now)
    assert fp.main(["--compare", str(tmp_path / "a.csv"), "--base", str(tmp_path / "b.csv")]) == 0
    assert "new=2 new_changed=2" in capsys.readouterr().out


def test_saved_file_holds_hashes_only(tmp_path, monkeypatch, capsys):
    fp = load("osaka_fingerprint")
    import hashlib
    h = hashlib.md5(b"x").hexdigest()
    snap = {"__city__": {"city": h}, "pl_1": {**{c: h for c in fp.COLS}, "cache": h, "is_community_pick_value": "true"},
            "pl_2": {**{c: h for c in fp.COLS}, "cache": "", "is_community_pick_value": "false"}}
    monkeypatch.setattr(fp, "snapshot", lambda: snap)
    assert fp.main(["--save", str(tmp_path / "s.csv")]) == 0
    assert f"osaka places=2 city={h} cache=1" in capsys.readouterr().out
    rows = list(_csv.DictReader(open(tmp_path / "s.csv", encoding="utf-8", newline="")))
    assert list(rows[0]) == ["id", *fp.COLS, "cache", "is_community_pick_value", "city"]
    for r in rows:
        for k, v in r.items():
            if k == "id":
                continue
            assert v in ("", "true", "false") or (len(v) == 32 and all(ch in "0123456789abcdef" for ch in v)), (k, v)
    assert fp.read_file(tmp_path / "s.csv") == snap


def test_seed_cities_exclude_d087_hub_cities():
    # 작업 9로 cities.json에 새 거점 122곳이 들어가도, 권역 생성 씨앗·노트 거점 이름은 원래 48곳(오사카·도쿄 + 46)만
    seeds = jp_geo.seed_cities(SEED)
    assert len(seeds) == 48 and {"osaka", "tokyo", "hakone"} <= set(seeds) and "miyakojima" not in seeds
    notes = load("parse_region_notes")
    assert "ama" not in notes.hubs_ko().values() and "osaka" in notes.hubs_ko().values()


def test_seed_cities_without_hub_names_is_all_cities(tmp_path):
    (tmp_path / "cities.json").write_text(_json.dumps({"cities": {"osaka": {}, "x": {}}}), encoding="utf-8")
    assert set(jp_geo.seed_cities(tmp_path)) == {"osaka", "x"}
