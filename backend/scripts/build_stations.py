"""Overture base 테마 infrastructure(transit 역) → station. 도시(--city, 기본 osaka) bbox의 철도·지하철역(R5 전철 추정).

  python scripts/build_stations.py --dry-run         → S3에서 DuckDB로 읽어 DB 없이 행 수·표본만
  python scripts/build_stations.py --fixture         → 같은 역 전체를 app/fixtures/osaka_stations.json에 씀(DB 없을 때 서버가 씀)
  python scripts/build_stations.py [--release ...]   → DATABASE_URL로 upsert(DB 쓰기 — 민규 승인 후)
  python scripts/build_stations.py --city tokyo --fixture   → 도쿄 bbox 역 → app/fixtures/tokyo_stations.json

출처: Overture base 테마는 OpenStreetMap에서 나온 데이터라 ODbL 1.0이다 → /attributions에 "© OpenStreetMap contributors".
역 표는 서버 내부 계산(이동시간 추정)에만 쓴다. 추정 시간을 공개 화면에 보여 주므로 ODbL 4.6(파생 DB·만든 방법 제공)이
걸릴 수 있다 — 대응안은 R5 보고(공개 파일은 아직 만들지 않음).
Places 테마의 역 분류(train_station 등)는 승강장·상점이 섞이고 좌표가 틀린 행이 많아(2026-12-07 조회) 쓰지 않는다.
노선(lines): OSM 태그 network·KSJ2:LIN을 ';'로 나누고 괄호 안 이름도 따로 넣는다(3자 미만 '本線' 같은 일반 이름은 뺌). 역 번호(ref, 예: M19·JR-O11)가
  있으면 앞 글자(노선 기호)를 "ref:M"처럼 더한다(같은 기호 = 같은 노선). 이름은 "…線"으로 끝나는 것만(회사 이름 제외).
  모두 없으면 빈 값(환승 여부 모름).
같은 이름·같은 노선이 DEDUP_M 안에 여러 개면(점·건물 중복) 하나만 남긴다.
"""
import argparse
import hashlib
import json
import re
import time

from ingest_common import BACKEND, CITY, add_city_arg, distance_m, get_city, in_bbox, print_stats, run_db

RELEASE = "2026-11-18.0"  # ingest_overture와 같은 릴리스로 고정(ID가 릴리스마다 바뀔 수 있음)
S3 = "s3://overturemaps-us-west-2/release/{release}/theme=base/type=infrastructure/*"
CLASSES = ("railway_station", "subway_station", "railway_halt")
DEDUP_M = 150
_PAREN = re.compile(r"[(（]([^)）]+)[)）]")
_REF = re.compile(r"^\s*([A-Za-z]+(?:-[A-Za-z]+)?)")


def fixture_path(city: str = CITY):
    return BACKEND / "app" / "fixtures" / get_city(city).stations_fixture


def station_id(gers_id: str) -> str:
    return f"st_{hashlib.sha1(gers_id.encode('utf-8')).hexdigest()[:16]}"


def parse_lines(tags: dict | None) -> list[str]:
    """'阪急電鉄京都本線;阪急電鉄宝塚本線' · '1号線(御堂筋線)' · ref 'M21;Y16' → 노선 목록(순서 유지, 중복 없음)."""
    tags = tags or {}
    out: list[str] = []
    for key in ("network", "KSJ2:LIN"):
        for part in (tags.get(key) or "").split(";"):
            for name in [_PAREN.sub("", part), *_PAREN.findall(part)]:
                name = name.strip()
                # '本線'처럼 회사 없는 일반 이름(3자 미만)과 '南海電鉄' 같은 회사 이름은 다른 노선과 같아 보여 뺀다
                if len(name) >= 3 and name.endswith("線") and name not in out:
                    out.append(name)
    for part in (tags.get("ref") or "").split(";"):
        if (m := _REF.match(part)) and (code := f"ref:{m.group(1).upper()}") not in out:
            out.append(code)
    return out


def to_station(r: dict, city: str = CITY) -> dict:
    return {"id": station_id(r["id"]), "gers_id": r["id"], "city": city, "name_ja": r["name"],
            "name_ko": (r.get("common") or {}).get("ko"), "lat": r["lat"], "lng": r["lng"],
            "lines": parse_lines(r.get("source_tags"))}


def filter_rows(rows: list[dict], city: str = CITY):
    bbox = get_city(city).bbox
    stats = {"fetched": len(rows), "in_bbox": 0, "no_name": 0, "duplicate": 0, "rows": 0}
    in_box = [r for r in rows if r["class"] in CLASSES and in_bbox(r["lat"], r["lng"], bbox)]
    stats["in_bbox"] = len(in_box)
    named = [r for r in in_box if (r["name"] or "").strip()]
    stats["no_name"] = len(in_box) - len(named)
    kept: list[dict] = []
    for s in sorted((to_station(r, city) for r in named), key=lambda s: s["gers_id"]):
        if any(k["name_ja"] == s["name_ja"] and k["lines"] == s["lines"]
               and distance_m(k["lat"], k["lng"], s["lat"], s["lng"]) <= DEDUP_M for k in kept):
            stats["duplicate"] += 1
            continue
        kept.append(s)
    stats["rows"] = len(kept)
    return kept, stats


def fixture_rows(stations: list[dict]) -> list[dict]:
    """DB 표와 같은 역 전체(bbox 안 약 350곳). 범위를 줄이면 DB 없을 때 외곽 장소만 옛 식이 섞인다."""
    return [{k: s[k] for k in ("id", "name_ja", "name_ko", "lines")} | {"lat": round(s["lat"], 6), "lng": round(s["lng"], 6)}
            for s in stations]


UPSERT_SQL = """
INSERT INTO station (id, city, name_ja, name_ko, geom, lines, gers_id, updated_at)
VALUES (%(id)s, %(city)s, %(name_ja)s, %(name_ko)s,
        ST_SetSRID(ST_MakePoint(%(lng)s::float8, %(lat)s::float8), 4326)::geography,
        %(lines)s, %(gers_id)s, now())
ON CONFLICT (id) DO UPDATE SET
    name_ja = EXCLUDED.name_ja, name_ko = EXCLUDED.name_ko, geom = EXCLUDED.geom,
    lines = EXCLUDED.lines, updated_at = now()
"""


def fetch_rows(release: str, city: str = CITY):
    import duckdb

    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2';")
    b = get_city(city).bbox
    classes = ", ".join(f"'{c}'" for c in CLASSES)
    sql = f"""
        SELECT id, class, names.primary AS name, names.common AS common, source_tags,
               (bbox.ymin + bbox.ymax) / 2 AS lat, (bbox.xmin + bbox.xmax) / 2 AS lng
        FROM read_parquet('{S3.format(release=release)}', hive_partitioning = true)
        WHERE bbox.xmin BETWEEN {b['min_lng']} AND {b['max_lng']}
          AND bbox.ymin BETWEEN {b['min_lat']} AND {b['max_lat']}
          AND subtype = 'transit' AND class IN ({classes})
    """
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--release", default=RELEASE, help=f"Overture 릴리스(기본 {RELEASE})")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="DB 접속 없이 행 수·표본만 출력")
    mode.add_argument("--fixture", action="store_true", help="DB 대신 app/fixtures/<도시>_stations.json에 씀")
    add_city_arg(ap)
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    t0 = time.monotonic()
    raw = fetch_rows(args.release, args.city)
    stations, stats = filter_rows(raw, args.city)
    print(f"[stations] city={args.city} release={args.release} 읽기 {time.monotonic() - t0:.0f}초")
    print_stats("stations", stats)
    print_stats("stations 정보", {"노선 있음": sum(1 for s in stations if s["lines"]),
                                  "한국어 이름 있음": sum(1 for s in stations if s["name_ko"])})
    for s in stations[:5]:
        print(f"  표본 {s['id']} {s['name_ja']} / {s['name_ko']} {s['lat']:.4f},{s['lng']:.4f} {s['lines']}")
    if args.dry_run:
        return
    if not stations or not any(s["lines"] for s in stations):  # 스키마·분류가 바뀌어 비었는데 덮어쓰지 않게
        raise SystemExit("[stations] 역 0곳이거나 노선 정보가 하나도 없음 — 쓰지 않고 중단")
    if args.fixture:
        rows = fixture_rows(stations)
        out = fixture_path(args.city)
        out.write_text(json.dumps({"city": args.city, "source": f"Overture base {args.release} (ODbL, © OpenStreetMap contributors)",
                                            "stations": rows}, ensure_ascii=False, indent=1) + "\n",
                                encoding="utf-8", newline="\n")
        print(f"[stations] fixture {len(rows)}곳 → {out.relative_to(BACKEND)}")
        return

    def work(conn):
        with conn.cursor() as cur:
            cur.executemany(UPSERT_SQL, stations)
            n = cur.execute("SELECT count(*) FROM station WHERE city = %s", (args.city,)).fetchone()[0]
        print(f"[stations] DB station({args.city}) = {n}  (release {args.release} — INDEX에 기록)")

    run_db(work)


if __name__ == "__main__":
    main()
