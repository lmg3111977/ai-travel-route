"""Overture places(최신 릴리스) → place. 도시(--city, 기본 osaka) bbox의 카페·식당, 체인 제외(D-032·D-040).

  python scripts/ingest_overture.py --dry-run            → S3에서 DuckDB로 읽어 DB 없이 행 수만
  python scripts/ingest_overture.py [--release 2026-11-18.0]   → DATABASE_URL로 upsert
  python scripts/ingest_overture.py --city tokyo --dry-run      → 도쿄 bbox·출발 지점

릴리스는 RELEASE에 고정한다(릴리스가 바뀌면 GERS ID가 바뀔 수 있어 재실행 때 중복이 생김). 바꿀 때는 --release로 명시.

분류: 2026-09 릴리스에서 categories(primary)가 없어져 taxonomy로 같은 뜻을 고른다.
  카페 = taxonomy.primary 또는 hierarchy에 cafe·coffee_shop / 식당 = restaurant가 있거나 primary가 *_restaurant.
필터 순서: bbox → 이름 있음 → 분류 → confidence ≥ 0.7 → 체인 제외(같은 brand가 bbox 안 3곳 이상, 분류·confidence와 무관하게 셈).
상한(D-032 "30~60곳"): 출발 지점(오사카 난바·우메다, 도쿄 신주쿠·시부야·도쿄·아사쿠사) × 테마(cafe·food) 칸마다
  직선 3km 안에서 출처 수(sources 개수) ↓ → confidence ↓ → gers_id 순으로 상위 15곳, 여러 출발 지점에서 겹치면 한 번만
  → 오사카 최대 60곳, 도쿄 최대 120곳.
"""
import argparse
import time

from ingest_common import (CITY, add_city_arg, distance_m, get_city, has_japanese, in_bbox, place_id,
                           print_stats, run_db)

MIN_CONFIDENCE = 0.7   # [조정] D-040
CHAIN_MIN = 3
RADIUS_M = 3000        # [조정] 출발 지점에서 직선 거리(정본 half 반경)
CAP_PER_CELL = 15      # [조정] 출발 지점 × 테마 칸마다 고르는 수
THEMES = ("cafe", "food")
RELEASE = "2026-11-18.0"  # S2a 시점 최신(STAC catalog latest)
S3 = "s3://overturemaps-us-west-2/release/{release}/theme=places/type=place/*"


def theme_for(primary: str | None, hierarchy: list[str] | None) -> str | None:
    cats = set(hierarchy or [])
    if primary:
        cats.add(primary)
    if cats & {"cafe", "coffee_shop"}:
        return "cafe"
    if "restaurant" in cats or (primary or "").endswith("_restaurant"):
        return "food"
    return None


def _brand_key(brand: str | None) -> str | None:
    return " ".join(brand.lower().split()) if brand else None


def filter_rows(rows: list[dict], city: str = CITY):
    bbox = get_city(city).bbox
    stats = {"fetched": len(rows), "in_bbox": 0, "no_name": 0, "category": 0, "confidence": 0,
             "chain_excluded": 0, "rows": 0}
    in_box = [r for r in rows if in_bbox(r["lat"], r["lng"], bbox)]
    stats["in_bbox"] = len(in_box)
    named = [r for r in in_box if (r["name"] or "").strip()]
    stats["no_name"] = len(in_box) - len(named)
    brand_count: dict[str, int] = {}
    for r in in_box:
        if (b := _brand_key(r.get("brand"))):
            brand_count[b] = brand_count.get(b, 0) + 1
    cat = [r for r in named if theme_for(r["primary"], r["hierarchy"])]
    stats["category"] = len(cat)
    conf = [r for r in cat if (r["confidence"] or 0) >= MIN_CONFIDENCE]
    stats["confidence"] = len(conf)
    kept = [r for r in conf if brand_count.get(_brand_key(r.get("brand")), 0) < CHAIN_MIN]
    stats["chain_excluded"] = len(conf) - len(kept)
    stats["rows"] = len(kept)
    return kept, stats


def cap_rows(rows: list[dict], city: str = CITY):
    """필터를 통과한 행에서 칸(출발 지점 × 테마)마다 상위 CAP_PER_CELL곳. 반환 (고른 행, 칸별 고른 수)."""
    picked, seen, cells = [], set(), {}
    for sp_name, sp in get_city(city).start_points.items():
        for theme in THEMES:
            cand = [r for r in rows if theme_for(r["primary"], r["hierarchy"]) == theme
                    and distance_m(sp["lat"], sp["lng"], r["lat"], r["lng"]) <= RADIUS_M]
            cand.sort(key=lambda r: (-(r["n_sources"] or 0), -(r["confidence"] or 0), r["id"]))
            top = cand[:CAP_PER_CELL]
            cells[f"{sp_name}/{theme}"] = len(top)
            for r in top:
                if r["id"] not in seen:
                    seen.add(r["id"])
                    picked.append(r)
    return picked, cells


def to_place(r: dict, city: str = CITY) -> dict:
    name = r["name"]
    ja = has_japanese(name)
    return {
        "id": place_id("ov", r["id"]), "city": city, "gers_id": r["id"],
        "name_ja": name if ja else None, "name_en": None if ja else name,
        "lat": r["lat"], "lng": r["lng"], "coord_source": "overture",
        "theme": theme_for(r["primary"], r["hierarchy"]), "origin": "overture",
        "lesser_known": True,  # A-4: 위키보이지 본 문서·갤러리 지도에 없음. S2b 매칭 뒤 다시 계산
        "overture_sources": sorted(set(r.get("datasets") or [])),
    }


UPSERT_SQL = """
INSERT INTO place (id, city, name_ja, name_en, geom, coord_source, theme, origin, lesser_known,
                   gers_id, overture_sources, updated_at)
VALUES (%(id)s, %(city)s, %(name_ja)s, %(name_en)s,
        ST_SetSRID(ST_MakePoint(%(lng)s::float8, %(lat)s::float8), 4326)::geography,
        %(coord_source)s, %(theme)s, %(origin)s, %(lesser_known)s, %(gers_id)s, %(overture_sources)s, now())
ON CONFLICT (id) DO UPDATE SET
    name_ja = COALESCE(EXCLUDED.name_ja, place.name_ja),
    name_en = COALESCE(EXCLUDED.name_en, place.name_en),
    overture_sources = EXCLUDED.overture_sources,
    geom = CASE WHEN place.coord_source IS NULL OR place.coord_source = 'overture'
                THEN EXCLUDED.geom ELSE place.geom END,
    coord_source = CASE WHEN place.coord_source IS NULL OR place.coord_source = 'overture'
                        THEN EXCLUDED.coord_source ELSE place.coord_source END,
    updated_at = now()
"""


def fetch_rows(release: str, city: str = CITY):
    import duckdb

    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs; SET s3_region='us-west-2';")
    b = get_city(city).bbox
    # 점 데이터라 bbox.xmin/ymin = 경도/위도. 분류·체인 판정은 파이썬에서(시험 가능하게).
    sql = f"""
        SELECT id, names.primary AS name, taxonomy.primary AS "primary",
               taxonomy.hierarchy AS hierarchy, confidence, brand.names.primary AS brand,
               bbox.ymin AS lat, bbox.xmin AS lng,
               list_distinct([s.dataset FOR s IN sources]) AS datasets, len(sources) AS n_sources
        FROM read_parquet('{S3.format(release=release)}', hive_partitioning = true)
        WHERE bbox.xmin BETWEEN {b['min_lng']} AND {b['max_lng']}
          AND bbox.ymin BETWEEN {b['min_lat']} AND {b['max_lat']}
    """
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--release", default=RELEASE, help=f"Overture 릴리스(기본 {RELEASE})")
    ap.add_argument("--dry-run", action="store_true", help="DB 접속 없이 가져온·걸러진 행 수만 출력")
    add_city_arg(ap)
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    t0 = time.monotonic()
    release = args.release
    raw = fetch_rows(release, args.city)
    kept, stats = filter_rows(raw, args.city)
    print(f"[overture] city={args.city} release={release} 읽기 {time.monotonic() - t0:.0f}초")
    print_stats("overture", stats)
    picked, cells = cap_rows(kept, args.city)
    print_stats("overture 칸별", cells)
    print(f"[overture] 상한 적용 후 최종 {len(picked)}행 (출발 지점 간 중복 {sum(cells.values()) - len(picked)}곳 제외)")
    places = [to_place(r, args.city) for r in picked]
    themes = {}
    for p in places:
        themes[p["theme"]] = themes.get(p["theme"], 0) + 1
    print_stats("overture 테마", themes)
    if args.dry_run:
        return

    from psycopg.types.json import Jsonb

    def work(conn):
        with conn.cursor() as cur:
            cur.executemany(UPSERT_SQL, [{**p, "overture_sources": Jsonb(p["overture_sources"])}
                                         for p in places])
            n = cur.execute("SELECT count(*) FROM place WHERE origin = 'overture' AND city = %s",
                            [args.city]).fetchone()[0]
        print(f"[overture] DB place(origin=overture, city={args.city}) = {n}  (release {release} — INDEX에 기록)")

    run_db(work)


if __name__ == "__main__":
    main()
