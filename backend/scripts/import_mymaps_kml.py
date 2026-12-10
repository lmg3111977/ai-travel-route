"""내 지도(일관갤) KML → mymaps_row. 도시(--city, 기본 osaka) bbox 안의 핀만, place 행은 만들지 않는다(갤러리 장소는 S2b에서 구글 기준, D-038).

  python scripts/import_mymaps_kml.py --kml "<KML 경로>" --dry-run   → DB 없이 행 수만
  python scripts/import_mymaps_kml.py --kml "<KML 경로>"             → DATABASE_URL로 upsert
  python scripts/import_mymaps_kml.py --city tokyo --kml "<KML 경로>" --map-id "<내 지도 mid>" --dry-run
                                                                     → 도쿄 bbox 안 핀만(오사카 밖은 둘 다 필수)

KML 원본은 읽기만 한다(data/는 git 제외, 가져온 날 + 30일에 삭제 A-12). description은 버린다(D-031).
retrieved_at = KML 파일 수정 시각(내보낸 날). 이미 있는 행은 건드리지 않는다(ON CONFLICT DO NOTHING) —
S2b가 지운 lat·lng를 재적재로 되살리지 않기 위해서다(D-038).
"""
import argparse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from ingest_common import BACKEND, CITY, add_city_arg, get_city, in_bbox, name_norm, print_stats, run_db

K = "{http://www.opengis.net/kml/2.2}"
DEFAULT_MAP_ID = "1EiQnB5tzN-QwCPq-X4FaB_MEifMj00c"  # D-023 지도
DEFAULT_KML = BACKEND.parent / "data" / "[일본여행 관동이외 갤러리] 일본 여행 관광지 모음집.kml"

UPSERT_SQL = """
INSERT INTO mymaps_row (map_id, layer, name_norm, name, source_url, retrieved_at, lat, lng, match_status)
VALUES (%(map_id)s, %(layer)s, %(name_norm)s, %(name)s, %(source_url)s, %(retrieved_at)s,
        %(lat)s, %(lng)s, 'pending')
ON CONFLICT (map_id, layer, name_norm) DO NOTHING
"""


def parse_kml(path: Path, map_id: str = DEFAULT_MAP_ID, city: str = CITY):
    bbox = get_city(city).bbox
    doc = ET.parse(path).getroot().find(K + "Document")
    retrieved_at = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    source_url = f"https://www.google.com/maps/d/viewer?mid={map_id}"
    rows, seen = [], set()
    stats = {"total": 0, "in_bbox": 0, "duplicates": 0, "rows": 0}
    for folder in doc.findall(K + "Folder"):
        layer = (folder.findtext(K + "name") or "").strip()
        for pm in folder.iter(K + "Placemark"):
            coords = pm.findtext(".//" + K + "coordinates")
            if not coords:
                continue
            stats["total"] += 1
            lng, lat = (float(v) for v in coords.strip().split(",")[:2])
            if not in_bbox(lat, lng, bbox):
                continue
            stats["in_bbox"] += 1
            name = (pm.findtext(K + "name") or "").strip()
            key = (layer, name_norm(name))
            if not name or key in seen:
                stats["duplicates"] += 1
                continue
            seen.add(key)
            rows.append({"map_id": map_id, "layer": layer, "name_norm": key[1], "name": name,
                         "source_url": source_url, "retrieved_at": retrieved_at,
                         "lat": lat, "lng": lng})
    stats["rows"] = len(rows)
    return rows, stats


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kml", type=Path, help="KML 경로(오사카만 기본값, 다른 도시는 필수)")
    ap.add_argument("--map-id", help="내 지도 mid(오사카만 기본값, 다른 도시는 필수)")
    add_city_arg(ap)
    ap.add_argument("--dry-run", action="store_true", help="DB 접속 없이 가져온·걸러진 행 수만 출력")
    args = ap.parse_args(argv)
    if args.city == CITY:
        args.kml = args.kml or DEFAULT_KML
        args.map_id = args.map_id or DEFAULT_MAP_ID
    elif args.kml is None or not args.map_id:  # 빈 문자열(--map-id "")도 거절
        # 오사카 기본값으로 다른 도시 핀을 적재하면 map_id·source_url이 틀리고 PK 충돌로 조용히 빠진다.
        ap.error(f"--city {args.city}에는 --kml과 --map-id를 둘 다 지정해야 합니다")
    return args


def main(argv=None):
    args = parse_args(argv)
    rows, stats = parse_kml(args.kml, args.map_id, args.city)
    print_stats("mymaps", stats)
    if args.dry_run:
        return

    def work(conn):
        with conn.cursor() as cur:
            cur.executemany(UPSERT_SQL, rows)
            n = cur.execute("SELECT count(*) FROM mymaps_row WHERE map_id = %s", [args.map_id]).fetchone()[0]
        print(f"[mymaps] DB mymaps_row(map_id) = {n}")

    run_db(work)


if __name__ == "__main__":
    main()
