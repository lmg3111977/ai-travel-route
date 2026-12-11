"""전국 권역(D-087) 시험: 행정경계 단위·권역 모델·적재 스크립트를 DB·네트워크 없이 작은 세계로 본다."""
import importlib.util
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
