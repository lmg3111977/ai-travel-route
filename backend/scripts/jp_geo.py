"""전국 권역(D-087) 공간 도구: N03 행정경계 읽기·단위 합치기·점→단위·땅덩이·역 유무.

DB·네트워크를 쓰지 않는다. 받은 자료(`data/jp_open/`)는 경로 인자로만 읽는다.
좌표는 경도·위도(JGD2011 ≈ WGS84). 미터↔도는 위도별 근사(경도 1도 = 111,320·cos(lat) m).
"""
from __future__ import annotations

import csv
import json
import math
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

import shapefile
import shapely
import shapely.ops
from shapely import STRtree
from shapely.geometry import Point, shape
from shapely.geometry.base import BaseGeometry

M_PER_DEG = 111_320.0

LANDMASS_ANCHORS = {"honshu": (35.6812, 139.7671), "hokkaido": (43.0686, 141.3508),
                    "kyushu": (33.5897, 130.4207), "shikoku": (34.3503, 134.0467), "okinawa": (26.2124, 127.6792)}
NORTHERN_TERRITORIES = {"01695", "01696", "01697", "01698", "01699", "01700"}
TOKYO_WARDS = "13100"
TOKYO_WARDS_NAME = "特別区部"

# 현 이름 → JIS 현 코드(코드 없는 다각형용)
PREFS = ("北海道 青森県 岩手県 宮城県 秋田県 山形県 福島県 茨城県 栃木県 群馬県 埼玉県 千葉県 東京都 神奈川県 "
         "新潟県 富山県 石川県 福井県 山梨県 長野県 岐阜県 静岡県 愛知県 三重県 滋賀県 京都府 大阪府 兵庫県 "
         "奈良県 和歌山県 鳥取県 島根県 岡山県 広島県 山口県 徳島県 香川県 愛媛県 高知県 福岡県 佐賀県 "
         "長崎県 熊本県 大分県 宮崎県 鹿児島県 沖縄県").split()
PREF_CODE = {name: i + 1 for i, name in enumerate(PREFS)}

N03_FIELDS = ("N03_001", "N03_003", "N03_004", "N03_005", "N03_007")


@dataclass(frozen=True)
class N03Row:
    code: str | None
    pref_code: int
    gun_ja: str | None
    city_ja: str
    ward_ja: str | None
    geom: BaseGeometry


@dataclass(frozen=True)
class UnitShape:
    code: str
    pref_code: int
    name_ja: str
    gun_ja: str | None
    geom: BaseGeometry


def m_to_deg(m: float, lat: float) -> float:
    """m를 경도 방향 도로(위도 방향보다 큼 — 거리 '안'을 판정할 때 넉넉한 쪽)."""
    return m / (M_PER_DEG * max(math.cos(math.radians(lat)), 0.2))


def dist_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """짧은 거리 근사(평면, 위도 평균의 cos)."""
    k = math.cos(math.radians((lat1 + lat2) / 2))
    return math.hypot((lat2 - lat1) * M_PER_DEG, (lng2 - lng1) * M_PER_DEG * k)


def _shp_paths(path: Path) -> list[Path]:
    path = Path(path)
    if path.is_dir():
        found = sorted(p for p in path.rglob("*.shp"))
        if not found:
            raise SystemExit(f"{path}: .shp 없음")
        return found
    return [path]


def _reader(p: Path) -> shapefile.Reader:
    if p.suffix.lower() == ".zip":
        z = zipfile.ZipFile(p)
        shp = [n for n in z.namelist() if n.lower().endswith(".shp")]
        if len(shp) != 1:
            raise SystemExit(f"{p}: zip 안 .shp가 {len(shp)}개 — 풀어서 .shp 경로를 넘겨 주세요")
        stem = shp[0][:-4]
        return shapefile.Reader(shp=z.open(shp[0]), dbf=z.open(stem + ".dbf"), shx=z.open(stem + ".shx"),
                                encoding="utf-8")
    return shapefile.Reader(str(p), encoding="utf-8")


def iter_n03(path: Path) -> Iterator[N03Row]:
    """N03 shapefile(파일·폴더·zip) 행을 읽는다. 필요한 필드가 없으면 필드 목록과 함께 멈춘다."""
    for p in _shp_paths(path):
        r = _reader(p)
        names = [f[0] for f in r.fields[1:]]
        missing = [f for f in N03_FIELDS if f not in names]
        if missing:
            raise SystemExit(f"{p}: N03 필드 {missing} 없음 — 있는 필드 {names}")
        idx = {f: names.index(f) for f in N03_FIELDS}
        for sr in r.iterShapeRecords():
            rec = sr.record
            code = (rec[idx["N03_007"]] or "").strip() or None
            pref_name = (rec[idx["N03_001"]] or "").strip()
            pref = int(code[:2]) if code else PREF_CODE.get(pref_name, 0)
            geom = shape(sr.shape.__geo_interface__)
            if not geom.is_valid:
                geom = shapely.make_valid(geom)
            yield N03Row(code=code, pref_code=pref,
                         gun_ja=(rec[idx["N03_003"]] or "").strip() or None,
                         city_ja=(rec[idx["N03_004"]] or "").strip(),
                         ward_ja=(rec[idx["N03_005"]] or "").strip() or None,
                         geom=geom)


def unit_code_for(code: str | None, pref_code: int, city_ja: str, ward_ja: str | None,
                  designated: dict[tuple[int, str], str]) -> str | None:
    """N03 한 행의 단위 코드. 정령시 구 → 시, 23구 → 13100, 소속 미정지·북방영토 → None."""
    if not code or code in NORTHERN_TERRITORIES or code.endswith("000"):   # 현 코드만 붙은 소속 미정지
        return None
    if ward_ja and (pref_code, city_ja) in designated:
        return designated[(pref_code, city_ja)]
    if code.startswith("131") and 101 <= int(code[2:]) <= 123:
        return TOKYO_WARDS
    return code


def merge_units(rows: Iterable[N03Row], designated: dict[tuple[int, str], str]) -> dict[str, UnitShape]:
    parts: dict[str, list[BaseGeometry]] = {}
    meta: dict[str, tuple[int, str, str | None]] = {}
    for r in rows:
        u = unit_code_for(r.code, r.pref_code, r.city_ja, r.ward_ja, designated)
        if u is None:
            continue
        parts.setdefault(u, []).append(r.geom)
        if u not in meta:
            name = TOKYO_WARDS_NAME if u == TOKYO_WARDS else r.city_ja
            gun = None if (u == TOKYO_WARDS or r.ward_ja) else r.gun_ja
            meta[u] = (r.pref_code, name, gun)
    out = {}
    for u, gs in parts.items():
        pref, name, gun = meta[u]
        geom = gs[0] if len(gs) == 1 else shapely.union_all(gs)
        out[u] = UnitShape(code=u, pref_code=pref, name_ja=name, gun_ja=gun, geom=geom)
    return out


class UnitIndex:
    """점 → 단위 코드. 다각형 안이면 그 단위, 밖이면 snap_m 안 가장 가까운 단위."""

    def __init__(self, shapes: dict[str, BaseGeometry]):
        self.codes = list(shapes)
        self.geoms = [shapes[c] for c in self.codes]
        self.tree = STRtree(self.geoms)

    def unit_at(self, lat: float, lng: float, snap_m: float = 1000) -> str | None:
        pt = Point(lng, lat)
        hit = self.tree.query(pt, predicate="intersects")
        if len(hit):
            return self.codes[min(hit, key=lambda i: self.codes[i])]
        near = self.tree.query(pt, predicate="dwithin", distance=m_to_deg(snap_m, lat))
        best, best_d = None, None
        for i in near:
            q = shapely.ops.nearest_points(self.geoms[i], pt)[0]
            d = dist_m(lat, lng, q.y, q.x)
            if d <= snap_m and (best_d is None or d < best_d):
                best, best_d = self.codes[i], d
        return best


def _explode(g: BaseGeometry) -> list[BaseGeometry]:
    return [p for p in shapely.get_parts(g) if p.geom_type in ("Polygon", "MultiPolygon") and not p.is_empty]


def landmasses(shapes: dict[str, BaseGeometry], rep: dict[str, tuple[float, float]], tol_m: float = 100,
               anchors: dict[str, tuple[float, float]] = LANDMASS_ANCHORS) -> dict[str, str]:
    """단위 → 땅덩이 이름. 조각들이 tol_m 안에서 닿으면 한 덩이(union-find)."""
    part_geoms: list[BaseGeometry] = []
    part_unit: list[str] = []
    for code, g in shapes.items():
        for p in _explode(g):
            part_geoms.append(p)
            part_unit.append(code)
    tree = STRtree(part_geoms)
    parent = list(range(len(part_geoms)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    # 위도대별로 거리(도)를 달리해 한 번에 질의
    lats = [p.centroid.y for p in part_geoms]
    for i, j in zip(*_pairs_within(tree, part_geoms, lats, tol_m)):
        a, b = find(int(i)), find(int(j))
        if a != b:
            parent[max(a, b)] = min(a, b)

    unit_part: dict[str, int] = {}
    for code in shapes:
        lat, lng = rep[code]
        idx = [k for k in tree.query(Point(lng, lat), predicate="intersects") if part_unit[k] == code]
        if not idx:
            idx = [max((k for k in range(len(part_geoms)) if part_unit[k] == code),
                       key=lambda k: part_geoms[k].area)]
        unit_part[code] = find(idx[0])

    names: dict[int, str] = {}
    for name, (lat, lng) in anchors.items():
        hit = tree.query(Point(lng, lat), predicate="intersects")
        if not len(hit):
            hit = [tree.nearest(Point(lng, lat))]
        names[find(int(hit[0]))] = name
    members: dict[int, list[str]] = {}
    for code, root in unit_part.items():
        members.setdefault(root, []).append(code)
    for root, codes in members.items():
        names.setdefault(root, "L" + min(codes))
    return {code: names[root] for code, root in unit_part.items()}


def _pairs_within(tree: STRtree, geoms: list[BaseGeometry], lats: list[float], tol_m: float):
    import numpy as np
    out_i, out_j = [], []
    bands: dict[int, list[int]] = {}
    for k, lat in enumerate(lats):
        bands.setdefault(int(lat), []).append(k)
    for band, ks in bands.items():
        d = m_to_deg(tol_m, band + 1)
        src = np.array(ks)
        res = tree.query([geoms[k] for k in ks], predicate="dwithin", distance=d)
        out_i.append(src[res[0]])
        out_j.append(res[1])
    if not out_i:
        return np.array([], dtype=int), np.array([], dtype=int)
    return np.concatenate(out_i), np.concatenate(out_j)


def size_band(kind: str, population: int | None) -> str:
    if kind in ("special_wards", "designated"):
        return "metro"
    if kind in ("core", "special"):
        return "large"
    if kind in ("town", "village"):
        return "town"
    p = population or 0
    return "large" if p >= 200_000 else "mid" if p >= 50_000 else "small"


def station_points(path: Path) -> list[tuple[str, Point, BaseGeometry]]:
    """N02·S12 역(선): (역 이름, 선의 대표점, 선). S12는 승하차 최대값을 따로 `s12_passengers`로 읽는다."""
    r = _reader(Path(path))
    names = [f[0] for f in r.fields[1:]]
    key = "N02_005" if "N02_005" in names else "S12_001" if "S12_001" in names else None
    if key is None:
        raise SystemExit(f"{path}: 역 이름 필드(N02_005·S12_001) 없음 — 있는 필드 {names}")
    k = names.index(key)
    out = []
    for sr in r.iterShapeRecords():
        g = shape(sr.shape.__geo_interface__)
        out.append((sr.record[k], g.representative_point(), g))
    return out


def s12_passengers(path: Path) -> list[int]:
    """S12 역마다 가장 최근 해의 승하차 수(0이면 그 앞 해들 중 최근 값, 마지막 해에 폐지된 역은 0). station_points와 같은 순서."""
    r = _reader(Path(path))
    names = [f[0] for f in r.fields[1:]]
    # S12는 해마다 4필드 묶음(S12_006부터: 존재·중복·備考·승하차) → 승하차 = S12_009, 013, …, 061
    num_cols = [i for i, f in enumerate(r.fields[1:]) if f[1] == "N" and f[0].startswith("S12_")
                and int(f[0][4:]) >= 9 and (int(f[0][4:]) - 9) % 4 == 0]
    if not num_cols:
        raise SystemExit(f"{path}: S12 승하차 필드를 못 찾음 — 있는 필드 {names}")
    # 마지막 해 '데이터 유무' 코드(승하차 앞 2칸, S12_007 자리)가 4면 그 해에 역이 없음(폐지·노선 이관) → 0
    names_idx = {n: i for i, n in enumerate(names)}
    last_presence = names_idx.get(f"S12_{int(names[num_cols[-1]][4:]) - 2:03d}")
    out = []
    for rec in r.iterRecords():
        val = 0
        if last_presence is not None and rec[last_presence] == 4:
            out.append(0)
            continue
        for i in reversed(num_cols):
            v = rec[i] or 0
            if v:
                val = int(v)
                break
        out.append(val)
    return out


def has_station(unit_geom: BaseGeometry, stations: STRtree) -> bool:
    return len(stations.query(unit_geom, predicate="intersects")) > 0


def load_units_csv(path: Path) -> dict[str, dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return {r["code"]: r for r in csv.DictReader(f)}


def seed_cities(seed: Path) -> dict[str, dict]:
    """권역 생성 씨앗 도시 = cities.json 중 D-087 새 거점(jp_hub_names.csv)이 아닌 것. 새 거점은 생성 결과라
    다시 계산할 때 씨앗으로 넣으면 새·섬 권역이 모두 묶음(bundle)으로 바뀐다."""
    cities = json.loads((seed / "cities.json").read_text(encoding="utf-8"))["cities"]
    names = seed / "jp_hub_names.csv"
    if not names.exists():
        return cities
    with names.open(encoding="utf-8", newline="") as f:
        new = {r["code"] for r in csv.DictReader(f)}
    return {k: v for k, v in cities.items() if k not in new}
