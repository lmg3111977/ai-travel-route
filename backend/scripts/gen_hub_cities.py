"""D-087 새 거점의 city 행 만들기(설계 13절): seed/jp_regions.csv 중 cities.json에 없는 권역 → cities.json 항목 + city 시드 SQL.

기본은 미리보기(쓰지 않음). --write: cities.json 끝에 새 도시를 더하고 --sql-out(기본 0011)에 0009와 같은 모양의 INSERT를 쓴다.
--print-areas: app/note_parser.py NATIONWIDE_AREAS에 붙일 줄(지명 사전에 아직 없는 권역)을 출력한다.
이름표 seed/jp_hub_names.csv(code,name_ko,start_ko,start_ja,start_en,wikivoyage_main,source)가 새 거점을 모두 담아야 한다.
bbox(D-085 규칙): 거점점 ±5 km(지정도시 ±10 km) ∩ 거점 단위(N03) bbox, 0.01도 바깥으로 올림, 앞 도시 bbox와 겹치면 새 도시 쪽 변을
앞 도시 변 바로 바깥으로 자른다(앞 도시 행은 이미 적용돼 못 고침). DB·외부 호출 없음(N03는 로컬 파일).
"""
import argparse
import csv
import json
import math
import sys
from pathlib import Path
from typing import Sequence

import jp_geo

BACKEND = Path(__file__).resolve().parent.parent
SEED = BACKEND / "seed"
DATA = Path(r"C:\Users\lmg31\Desktop\ai여행루트\data")
KM_PER_DEG_LAT = 111.32
EPS = 1e-9   # 0.01 경계 값이 부동소수 오차로 한 칸 더 나가지 않게
COLS = "code, name_ko, bbox, start_points, country_code, timezone, currency, local_lang, active"


def _floor2(x: float) -> float:
    return round(math.floor(x * 100 + EPS) / 100, 2)


def _ceil2(x: float) -> float:
    return round(math.ceil(x * 100 - EPS) / 100, 2)


def _overlaps(a: dict, b: dict) -> bool:
    return (a["min_lat"] <= b["max_lat"] and b["min_lat"] <= a["max_lat"]
            and a["min_lng"] <= b["max_lng"] and b["min_lng"] <= a["max_lng"])


def hub_bbox(lat: float, lng: float, unit_bounds: tuple[float, float, float, float], designated: bool,
             others: Sequence[dict]) -> dict:
    """unit_bounds = shapely bounds(min_lng, min_lat, max_lng, max_lat). others = 앞 도시 bbox들(겹치면 이쪽을 자름)."""
    r = 10 if designated else 5
    dlat, dlng = r / KM_PER_DEG_LAT, r / (KM_PER_DEG_LAT * math.cos(math.radians(lat)))
    ux0, uy0, ux1, uy1 = unit_bounds
    b = {"min_lat": _floor2(max(lat - dlat, uy0)), "max_lat": _ceil2(min(lat + dlat, uy1)),
         "min_lng": _floor2(max(lng - dlng, ux0)), "max_lng": _ceil2(min(lng + dlng, ux1))}
    for o in others:
        if not _overlaps(b, o):
            continue
        cuts = []   # (남는 넓이, 자른 bbox) — 거점점이 남는 쪽만
        for side, edge in (("max_lat", round(o["min_lat"] - 0.01, 2)), ("min_lat", round(o["max_lat"] + 0.01, 2)),
                           ("max_lng", round(o["min_lng"] - 0.01, 2)), ("min_lng", round(o["max_lng"] + 0.01, 2))):
            c = {**b, side: edge}
            if c["min_lat"] <= lat <= c["max_lat"] and c["min_lng"] <= lng <= c["max_lng"] and not _overlaps(c, o):
                cuts.append(((c["max_lat"] - c["min_lat"]) * (c["max_lng"] - c["min_lng"]), c))
        if not cuts:
            raise SystemExit(f"거점점 ({lat}, {lng})이 앞 도시 bbox {o} 안이라 자를 수 없음 — 거점·출발 지점 확인")
        b = max(cuts, key=lambda t: t[0])[1]
    return b


def city_entry(region: dict, names: dict) -> dict:
    """region: jp_regions.csv 행 + unit_name_ja·radius_km·bbox. names: jp_hub_names.csv 행. cities.json 항목(키 순서 고정)."""
    code = region["code"]
    point = "N02/S12 역(국토수치정보, 노선 대표점)" if region["hub_point_source"] in ("s12", "n02") else \
        "청사 = Wikidata P625(seed/jp_units.csv 대표점)"
    return {"name_ko": names["name_ko"], "bbox": region["bbox"],
            "start_points": {code: {"lat": round(float(region["hub_lat"]), 4), "lng": round(float(region["hub_lng"]), 4)}},
            "wikivoyage_main": names["wikivoyage_main"], "stations_fixture": f"{code}_stations.json", "seed_prefix": f"{code}_",
            "source": f"{region['hub_point_name_ja']} = {point} · bbox rule {region['radius_km']}km ∩ N03 "
                      f"{region['unit_name_ja']} · https://en.wikivoyage.org/wiki/{names['wikivoyage_main'].replace(' ', '_')} "
                      f"· D-087 권역 거점"}


def _sql_row(code: str, e: dict) -> str:
    b, sp = json.dumps(e["bbox"], ensure_ascii=False), json.dumps(e["start_points"], ensure_ascii=False)
    return (f"    ('{code}', '{e['name_ko']}',\n     '{b}',\n     '{sp}',\n"
            f"     'JP', 'Asia/Tokyo', 'JPY', 'ja', false)")


def render_sql(entries: Sequence[tuple[str, dict]], header: str = "") -> str:
    """0009와 같은 모양: 머리말 → lock_timeout → INSERT … VALUES 행들 → ON CONFLICT (code) DO NOTHING(값 UPDATE 없음)."""
    rows = ",\n".join(_sql_row(c, e) for c, e in entries)
    return (f"{header}SET LOCAL lock_timeout = '5s';\n\nINSERT INTO city ({COLS}) VALUES\n{rows}\n"
            f"ON CONFLICT (code) DO NOTHING;\n")


def header_0011(codes: Sequence[str]) -> str:
    listed = ", ".join(f"'{c}'" for c in codes)
    return (
        "-- D-087(민규 2026-12-11): 전국 권역의 새 거점(새 권역·섬 권역 + 보류였던 미야코지마)을 비활성(active=false)으로 city 표에 넣는다.\n"
        "-- scripts/gen_hub_cities.py가 seed/jp_regions.csv·jp_hub_names.csv로 만든 파일이다(손으로 고치지 않음). 값은 seed/cities.json과\n"
        "--   같아야 한다(tests/test_multicity.py가 0009 뒤 파일을 함께 읽어 검사). region.hub_city(0010)가 이 행을 가리킨다.\n"
        "-- 순서: 0010(권역 표) 뒤. 이 행이 있어야 scripts/load_regions.py가 region 행을 넣는다. 비활성이라 GET /api/cities·요청 검사에는\n"
        "--   나오지 않는다(요청은 422). 백엔드 배포 순서와 무관(활성 도시만 읽음).\n"
        "-- 다시 돌려도 안전: ON CONFLICT (code) DO NOTHING(이미 있는 도시 값은 바꾸지 않음 — 바꿀 땐 다음 번호 파일).\n"
        "-- 되돌리기(0010보다 먼저): DELETE FROM region_unit; DELETE FROM region; 뒤 그 도시 장소·역이 없을 때만\n"
        f"--   DELETE FROM city WHERE code IN ({listed});\n"
        "--   그다음 DELETE FROM schema_migrations WHERE version = 11;\n")


def insert_into_cities_json(text: str, entries: Sequence[tuple[str, dict]]) -> str:
    """cities.json의 손 서식(도시당 4줄, CRLF)을 지키며 "cities" 끝에 더한다."""
    nl = "\r\n" if "\r\n" in text else "\n"
    tail = f"{nl}  }}{nl}}}"
    end = text.rstrip().rfind(tail.rstrip())
    if end < 0:
        raise SystemExit("cities.json 끝 모양을 못 찾음")
    blocks = []
    for code, e in entries:
        pad = " " * (4 + len(f'"{code}": '))
        d = lambda v: json.dumps(v, ensure_ascii=False)  # noqa: E731
        blocks.append(f'    "{code}": {{"name_ko": {d(e["name_ko"])}, "bbox": {d(e["bbox"])},{nl}'
                      f'{pad}"start_points": {d(e["start_points"])},{nl}'
                      f'{pad}"wikivoyage_main": {d(e["wikivoyage_main"])}, "stations_fixture": {d(e["stations_fixture"])}, '
                      f'"seed_prefix": {d(e["seed_prefix"])},{nl}'
                      f'{pad}"source": {d(e["source"])}}}')
    return text[:end] + "," + nl + ("," + nl).join(blocks) + text[end:]


def unit_bounds(n03: Path, units: dict[str, dict], codes: set[str]) -> dict[str, tuple[float, float, float, float]]:
    designated = {(int(u["pref_code"]), u["name_ja"]): c for c, u in units.items() if u["kind"] == "designated"}
    rows = (r for r in jp_geo.iter_n03(n03)
            if jp_geo.unit_code_for(r.code, r.pref_code, r.city_ja, r.ward_ja, designated) in codes)
    return {c: s.geom.bounds for c, s in jp_geo.merge_units(rows, designated).items()}


def read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def build(seed: Path, n03: Path) -> list[tuple[str, dict]]:
    cities = json.loads((seed / "cities.json").read_text(encoding="utf-8"))["cities"]
    units = jp_geo.load_units_csv(seed / "jp_units.csv")
    regions = [r for r in read_csv(seed / "jp_regions.csv") if r["code"] not in cities]
    names = {r["code"]: r for r in read_csv(seed / "jp_hub_names.csv")}
    missing = [r["code"] for r in regions if r["code"] not in names]
    if missing:
        raise SystemExit(f"jp_hub_names.csv에 없는 새 거점 {len(missing)}: {' '.join(missing)}")
    bounds = unit_bounds(n03, units, {r["hub_unit"] for r in regions})
    others = [c["bbox"] for c in cities.values()]
    out = []
    for r in regions:
        u = units[r["hub_unit"]]
        designated = u["kind"] in ("designated", "special_wards")
        bbox = hub_bbox(float(r["hub_lat"]), float(r["hub_lng"]), bounds[r["hub_unit"]], designated, others)
        e = city_entry({**r, "unit_name_ja": u["name_ja"], "radius_km": 10 if designated else 5, "bbox": bbox}, names[r["code"]])
        others.append(bbox)
        out.append((r["code"], e))
    return out


def area_lines(seed: Path, known: set[str]) -> list[str]:
    lines = []
    for r in read_csv(seed / "jp_hub_names.csv"):
        if r["code"] not in known:
            t = ", ".join(json.dumps(r[k], ensure_ascii=False) for k in ("start_ko", "start_ja", "start_en"))
            lines.append(f'    "{r["code"]}": {{"{r["code"]}": ({t})}},')
    return lines


def parse_args(argv):
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--seed-dir", type=Path, default=SEED)
    p.add_argument("--n03", type=Path, default=DATA / "jp_open" / "N03")
    p.add_argument("--sql-out", type=Path, default=BACKEND / "migrations" / "0011_jp_region_hub_cities.sql")
    p.add_argument("--write", action="store_true", help="cities.json·SQL 쓰기(기본은 미리보기)")
    p.add_argument("--print-areas", action="store_true", help="NATIONWIDE_AREAS에 붙일 줄 출력")
    return p.parse_args(argv)


def main(argv=None) -> int:
    a = parse_args(argv)
    if a.print_areas:
        sys.path.insert(0, str(BACKEND))
        from app import note_parser
        print("\n".join(area_lines(a.seed_dir, set(note_parser.CITY_AREAS))))
        return 0
    entries = build(a.seed_dir, a.n03)
    print(f"new_hubs={len(entries)}")
    for code, e in entries:
        b = e["bbox"]
        print(f"  {code} {e['name_ko']} {b['min_lat']}~{b['max_lat']} {b['min_lng']}~{b['max_lng']} {e['wikivoyage_main']}")
    if not entries or not a.write:
        return 0
    if a.sql_out.exists():
        raise SystemExit(f"{a.sql_out.name}가 이미 있음 — 적용된 마이그레이션은 고치지 않는다(다음 번호로 --sql-out)")
    cj = a.seed_dir / "cities.json"
    cj.write_bytes(insert_into_cities_json(cj.read_bytes().decode("utf-8"), entries).encode("utf-8"))
    a.sql_out.write_text(render_sql(entries, header_0011([c for c, _ in entries])), encoding="utf-8", newline="\n")
    print(f"wrote cities.json(+{len(entries)}) {a.sql_out.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
