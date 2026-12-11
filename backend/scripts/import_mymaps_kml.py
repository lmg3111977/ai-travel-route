"""내 지도(일관갤) KML → mymaps_row. 일본 전국 핀을 행정경계 단위(unit_code)와 함께 넣는다(D-087).
place 행은 만들지 않는다(갤러리 장소는 S2b에서 구글 기준, D-038).

  python -X utf8 scripts/import_mymaps_kml.py --n03 <N03 shp나 폴더> --dry-run [--pins-out seed/jp_unit_pins.csv]
                                                         → DB 없이 행 수·단위 배정만(단위별 핀 수 CSV)
  python -X utf8 scripts/import_mymaps_kml.py --n03 <N03 shp나 폴더>   → DATABASE_URL로 upsert

'참고사항' 레이어는 메모라 건너뛴다. 핀이 어느 단위 다각형에도 안 들면 1 km 안 가장 가까운 단위,
그 밖은 `seed/mymaps_unit_overrides.csv`(layer,name_norm,unit_code,reason)로 정하고, 그래도 없으면 목록을 내고 종료 코드 1.
같은 레이어·이름 핀은 첫 핀만 남고(기본키), 100 m 넘게 떨어졌으면 경고한다.

KML 원본은 읽기만 한다(data/는 git 제외, 가져온 날 + 30일에 삭제 A-12). description은 버린다(D-031).
retrieved_at = KML 파일 수정 시각(내보낸 날). 이미 있는 행은 비어 있는 unit_code만 채우고 좌표·상태는 건드리지 않는다 —
S2b가 지운 lat·lng를 재적재로 되살리지 않기 위해서다(D-038).
"""
import argparse
import csv
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from ingest_common import BACKEND, name_norm, print_stats, run_db

K = "{http://www.opengis.net/kml/2.2}"
DEFAULT_MAP_ID = "1EiQnB5tzN-QwCPq-X4FaB_MEifMj00c"  # D-023 지도
DATA = Path(r"C:\Users\lmg31\Desktop\ai여행루트\data")   # 메인 폴더 data(git 제외) — 워크트리에서도 같은 원본
DEFAULT_KML = DATA / "mymaps_jp_2026-12-11.kml"
DEFAULT_N03 = DATA / "jp_open" / "N03"
DEFAULT_OVERRIDES = BACKEND / "seed" / "mymaps_unit_overrides.csv"
DEFAULT_CLASS = BACKEND / "seed" / "jp_city_class.csv"
SKIP_LAYERS = ("참고사항",)
SNAP_M = 1000
FAR_DUP_M = 100

UPSERT_SQL = """
INSERT INTO mymaps_row (map_id, layer, name_norm, name, source_url, retrieved_at, lat, lng, unit_code, match_status)
VALUES (%(map_id)s, %(layer)s, %(name_norm)s, %(name)s, %(source_url)s, %(retrieved_at)s,
        %(lat)s, %(lng)s, %(unit_code)s, 'pending')
ON CONFLICT (map_id, layer, name_norm) DO UPDATE SET unit_code = EXCLUDED.unit_code
WHERE mymaps_row.unit_code IS NULL
"""


def read_overrides(path: Path) -> dict[tuple[str, str], str]:
    if not path.exists():
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        return {(r["layer"], r["name_norm"]): r["unit_code"] for r in csv.DictReader(f)}


def parse_kml(path: Path, map_id: str, index: "jp_geo.UnitIndex", overrides: dict[tuple[str, str], str]):
    import jp_geo  # 늦게 불러옴: expire_cache가 UPSERT_SQL만 읽을 때 shapely·pyshp가 없어도 되게

    doc = ET.parse(path).getroot().find(K + "Document")
    retrieved_at = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    source_url = f"https://www.google.com/maps/d/viewer?mid={map_id}"
    rows, first = [], {}
    stats = dict.fromkeys(("total", "skipped_layer", "duplicates", "far_duplicates", "snapped",
                           "overridden", "unassigned", "rows"), 0)
    for folder in doc.findall(K + "Folder"):
        layer = (folder.findtext(K + "name") or "").strip()
        for pm in folder.iter(K + "Placemark"):
            coords = pm.findtext(".//" + K + "coordinates")
            if not coords:
                continue
            stats["total"] += 1
            if layer in SKIP_LAYERS:
                stats["skipped_layer"] += 1
                continue
            lng, lat = (float(v) for v in coords.strip().split(",")[:2])
            name = (pm.findtext(K + "name") or "").strip()
            key = (layer, name_norm(name))
            if not name or key in first:
                stats["duplicates"] += 1
                if key in first:
                    d = jp_geo.dist_m(lat, lng, *first[key])
                    if d > FAR_DUP_M:
                        stats["far_duplicates"] += 1
                        print(f"[mymaps] 경고: 같은 레이어·이름인데 {d:.0f} m 떨어진 핀 — {layer} / {name} (뒤 핀은 빠짐)")
                continue
            first[key] = (lat, lng)
            if key in overrides:
                unit = overrides[key]
                stats["overridden"] += 1
            else:
                unit = index.unit_at(lat, lng, snap_m=0)
                if unit is None:
                    unit = index.unit_at(lat, lng, snap_m=SNAP_M)
                    if unit is not None:
                        stats["snapped"] += 1
            if unit is None:
                stats["unassigned"] += 1
            rows.append({"map_id": map_id, "layer": layer, "name_norm": key[1], "name": name,
                         "source_url": source_url, "retrieved_at": retrieved_at,
                         "lat": lat, "lng": lng, "unit_code": unit})
    stats["rows"] = len(rows)
    return rows, stats


def build_index(n03_paths: list[Path], class_csv: Path = DEFAULT_CLASS) -> "jp_geo.UnitIndex":
    import jp_geo

    designated = {}
    if class_csv.exists():
        with open(class_csv, encoding="utf-8", newline="") as f:
            designated = {(int(r["pref_code"]), r["name_ja"]): r["code"]
                          for r in csv.DictReader(f) if r["kind"] == "designated"}
    units = jp_geo.merge_units((r for p in n03_paths for r in jp_geo.iter_n03(p)), designated)
    return jp_geo.UnitIndex({c: u.geom for c, u in units.items()})


def write_pins(path: Path, rows: list[dict]) -> None:
    counts = Counter(r["unit_code"] for r in rows if r["unit_code"])
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["unit", "pins"])
        w.writerows(sorted(counts.items()))


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kml", type=Path, default=DEFAULT_KML, help="KML 경로(기본: 메인 폴더 data의 전국 KML 사본)")
    ap.add_argument("--map-id", default=DEFAULT_MAP_ID, help="내 지도 mid(기본 D-023 지도)")
    ap.add_argument("--n03", type=Path, nargs="+", default=[DEFAULT_N03], help="N03 행정경계 shp나 폴더")
    ap.add_argument("--overrides", type=Path, default=DEFAULT_OVERRIDES, help="핀 단위 덮어쓰기 CSV")
    ap.add_argument("--pins-out", type=Path, help="단위별 핀 수 CSV(unit,pins)")
    ap.add_argument("--dry-run", action="store_true", help="DB 접속 없이 행 수·단위 배정만 출력")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    missing = [p for p in args.n03 if not p.exists()]
    if missing:
        raise SystemExit(f"N03 경로 없음: {', '.join(map(str, missing))} — --n03으로 지정하세요")
    index = build_index(args.n03)
    rows, stats = parse_kml(args.kml, args.map_id, index, read_overrides(args.overrides))
    print_stats("mymaps", stats)
    if stats["unassigned"]:
        for r in rows:
            if r["unit_code"] is None:
                print(f"[mymaps] 단위 배정 안 됨: {r['layer']} / {r['name']} ({r['lat']:.3f}, {r['lng']:.3f})")
        print(f"[mymaps] {args.overrides}에 layer,name_norm,unit_code,reason 행을 더하고 다시 돌리세요")
        return 1
    if args.pins_out:
        write_pins(args.pins_out, rows)
        print(f"[mymaps] 단위별 핀 수 → {args.pins_out} (단위 {len({r['unit_code'] for r in rows})}개)")
    if args.dry_run:
        return 0

    def work(conn):
        with conn.cursor() as cur:
            cur.executemany(UPSERT_SQL, rows)
            n, nulls = cur.execute("SELECT count(*), count(*) FILTER (WHERE unit_code IS NULL) FROM mymaps_row "
                                   "WHERE map_id = %s", [args.map_id]).fetchone()
        print(f"[mymaps] DB mymaps_row(map_id) = {n}, unit_code 빈 행 = {nulls}")

    run_db(work)
    return 0


if __name__ == "__main__":
    sys.exit(main())
