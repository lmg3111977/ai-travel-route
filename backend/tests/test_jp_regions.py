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
