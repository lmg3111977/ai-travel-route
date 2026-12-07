"""구글 위치 30일 캐시 재조회·삭제 + 내 지도 핀 좌표 만료 + 끝 기준 검사 — S2b(D-025·D-038·A-10·A-12).

  python -X utf8 scripts/expire_cache.py --dry-run --sample   → DB·구글 없이 가짜 입력으로 대상·검사 출력
  python -X utf8 scripts/expire_cache.py --dry-run            → DB 읽기만
  python -X utf8 scripts/expire_cache.py [--limit 140]        → 재조회·삭제·핀 NULL 후 검사

place_geo_cache: fetched_at이 27일 넘으면 Place Details Essentials(id·location)로 다시 받는다(resolve_google_ids와
  같은 PlacesClient.get_location). 30일을 넘긴 행은 재조회에 실패하거나 --limit에 걸려 못 하면 지운다(30일 넘게 두지 않음).
  구글에서 사라진 장소(404)는 캐시를 지운다 → 그 장소는 위치가 없어 추천 SQL에서 빠진다.
mymaps_row: retrieved_at + 30일이 지나면 lat·lng를 NULL(검색 전이라도). KML 원본 삭제 기한도 출력한다(A-12, 파일은 지우지 않음).
끝 기준 "핀 좌표가 DB에 남지 않음·재적재로 되살아나지 않음"을 PASS/FAIL로 출력한다.
GetPlace 하루 쿼터 150 — --limit(기본 140)만큼만 부른다. 매일 한 번(S5 Cloud Scheduler) 돌리는 것을 가정한다.
"""
import argparse
import json
from datetime import datetime, timedelta

from ingest_common import BACKEND, env_value, print_stats
from resolve_google_ids import PlacesClient, PlacesError

REFRESH_AFTER_DAYS = 27  # [조정] 30일 전에 여유를 두고 재조회
MAX_DAYS = 30            # 구글 서비스 약관 B.14.3·D-025
DEFAULT_LIMIT = 140
SAMPLE = BACKEND / "tests" / "fixtures" / "s2b_sample.json"


def refresh_targets(cache_rows, now):
    refresh = [r for r in cache_rows if now - r["fetched_at"] > timedelta(days=REFRESH_AFTER_DAYS)]
    overdue = [r for r in refresh if now - r["fetched_at"] > timedelta(days=MAX_DAYS)]
    return {"refresh": refresh, "overdue": overdue}


def pin_expiry_targets(mymaps_rows, now):
    return [r for r in mymaps_rows if r["has_pin"] and r["retrieved_at"] + timedelta(days=MAX_DAYS) <= now]


def reimport_keeps_nulls() -> bool:
    """재적재(import_mymaps_kml)가 이미 있는 행을 건드리지 않는지 — NULL로 지운 핀이 되살아나지 않는다."""
    from import_mymaps_kml import UPSERT_SQL

    return "ON CONFLICT (map_id, layer, name_norm) DO NOTHING" in " ".join(UPSERT_SQL.split())


def end_checks(s):
    def line(ok, text):
        return f"{'PASS' if ok else 'FAIL'} {text}"

    return [
        line(s["searched_with_pin"] == 0, f"검색이 끝난 내 지도 행에 핀 좌표 없음 (남은 {s['searched_with_pin']})"),
        line(s["expired_pins"] == 0, f"가져온 지 30일 지난 핀 좌표 없음 (남은 {s['expired_pins']})"),
        line(s["gallery_with_geom"] == 0, f"갤러리 장소는 geom 없이 구글 캐시만 (geom 있는 행 {s['gallery_with_geom']})"),
        line(s["cache_over_30d"] == 0, f"30일 넘은 구글 위치 캐시 없음 (남은 {s['cache_over_30d']})"),
        line(s["google_cache_without_cache"] == 0,
             f"coord_source=google_cache인데 캐시가 없는 활성 장소 없음 ({s['google_cache_without_cache']})"),
        line(reimport_keeps_nulls(), "재적재가 지운 핀을 되살리지 않음(import_mymaps_kml ON CONFLICT DO NOTHING)"),
    ]


def refresh(client, targets, limit):
    """반환 (캐시 갱신 [(gid, lat, lng)], 캐시 삭제 [gid])."""
    updates, deletes = [], []
    for r in targets["refresh"][:limit]:
        try:
            lat, lng = client.get_location(r["google_place_id"])
        except PlacesError as e:
            if e.code != 404:  # 쿼터·네트워크: 재조회만 멈추고 받은 것 저장·30일 넘은 행 삭제는 한다
                print(f"[expire] 재조회 중단: {e}")
                break
            deletes.append(r["google_place_id"])
            continue
        updates.append((r["google_place_id"], lat, lng))
    done = {g for g, _, _ in updates} | set(deletes)
    deletes += [r["google_place_id"] for r in targets["overdue"] if r["google_place_id"] not in done]
    return updates, deletes


# ---------- DB ----------

CACHE_SQL = "SELECT google_place_id, fetched_at FROM place_geo_cache ORDER BY fetched_at"
MYMAPS_SQL = """
SELECT map_id, layer, name_norm, match_status, retrieved_at, (lat IS NOT NULL OR lng IS NOT NULL) AS has_pin
FROM mymaps_row
"""
STATS_SQL = """
SELECT
  (SELECT count(*) FROM mymaps_row WHERE match_status <> 'pending' AND (lat IS NOT NULL OR lng IS NOT NULL)),
  (SELECT count(*) FROM mymaps_row WHERE (lat IS NOT NULL OR lng IS NOT NULL)
                                    AND retrieved_at + interval '30 days' <= now()),
  (SELECT count(*) FROM place WHERE active AND is_community_pick AND geom IS NOT NULL),
  (SELECT count(*) FROM place_geo_cache WHERE fetched_at < now() - interval '30 days'),
  (SELECT count(*) FROM place p WHERE p.active AND p.coord_source = 'google_cache'
     AND NOT EXISTS (SELECT 1 FROM place_geo_cache c WHERE c.google_place_id = p.google_place_id))
"""
STAT_KEYS = ("searched_with_pin", "expired_pins", "gallery_with_geom", "cache_over_30d",
             "google_cache_without_cache")
UPDATE_CACHE_SQL = "UPDATE place_geo_cache SET lat = %s, lng = %s, fetched_at = now() WHERE google_place_id = %s"
DELETE_CACHE_SQL = "DELETE FROM place_geo_cache WHERE google_place_id = %s"
NULL_PINS_SQL = """
UPDATE mymaps_row SET lat = NULL, lng = NULL
WHERE (lat IS NOT NULL OR lng IS NOT NULL) AND retrieved_at + interval '30 days' <= now()
"""
KML_DEADLINE_SQL = "SELECT min(retrieved_at) + interval '30 days' FROM mymaps_row"


def sample_input():
    data = json.loads(SAMPLE.read_text(encoding="utf-8"))
    ts = datetime.fromisoformat
    now = ts(data["now"])
    cache = [{**r, "fetched_at": ts(r["fetched_at"])} for r in data["geo_cache"]]
    rows = [{**r, "retrieved_at": ts(r["retrieved_at"])} for r in data["mymaps_rows"]]
    cached = {c["google_place_id"] for c in cache}
    t = refresh_targets(cache, now)
    stats = {"searched_with_pin": sum(r["has_pin"] and r["match_status"] != "pending" for r in rows),
             "expired_pins": len(pin_expiry_targets(rows, now)),
             "gallery_with_geom": sum(bool(p.get("is_community_pick") and p.get("has_geom"))
                                      for p in data["places"]),
             "cache_over_30d": len(t["overdue"]),
             "google_cache_without_cache": sum(p.get("coord_source") == "google_cache"
                                               and p.get("google_place_id") not in cached for p in data["places"])}
    return now, cache, rows, stats


def print_plan(t, pins, limit):
    n = min(len(t["refresh"]), limit)
    print_stats("expire 계획", {"캐시_재조회": len(t["refresh"]), "그중_30일_넘음": len(t["overdue"]),
                               "핀_NULL": len(pins)})
    print(f"[expire] 예상 호출: Place Details Essentials {n} (GetPlace 하루 150, --limit {limit})")


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="구글 호출·DB 쓰기 없이 대상·검사만")
    ap.add_argument("--sample", action="store_true", help="DB 대신 tests/fixtures/s2b_sample.json(가짜 입력)")
    ap.add_argument("--limit", type=int, default=DEFAULT_LIMIT)
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.sample:
        print("[expire] [가짜 입력] tests/fixtures/s2b_sample.json")
        now, cache, rows, stats = sample_input()
        print_plan(refresh_targets(cache, now), pin_expiry_targets(rows, now), args.limit)
        for line in end_checks(stats):
            print(f"  {line}")
        return

    from app.db import connect

    with connect() as conn:
        with conn.cursor() as cur:
            now = cur.execute("SELECT now()").fetchone()[0]
            cache = [dict(zip(("google_place_id", "fetched_at"), r)) for r in cur.execute(CACHE_SQL)]
            cols = ("map_id", "layer", "name_norm", "match_status", "retrieved_at", "has_pin")
            rows = [dict(zip(cols, r)) for r in cur.execute(MYMAPS_SQL)]
            kml_deadline = cur.execute(KML_DEADLINE_SQL).fetchone()[0]
        conn.commit()
        t = refresh_targets(cache, now)
        print_plan(t, pin_expiry_targets(rows, now), args.limit)
        if kml_deadline:
            print(f"[expire] data/*.kml 원본 삭제 기한(A-12): {kml_deadline:%Y-%m-%d} (파일은 직접 지움)")
        if not args.dry_run:
            with conn.transaction(), conn.cursor() as cur:  # 구글과 무관한 핀 NULL은 먼저 커밋
                nulled = cur.execute(NULL_PINS_SQL).rowcount
            updates, deletes = [], [r["google_place_id"] for r in t["overdue"]]
            client, error = None, None
            if t["refresh"]:
                try:
                    client = PlacesClient(env_value("GOOGLE_MAPS_SERVER_KEY"))
                    updates, deletes = refresh(client, t, args.limit)
                except Exception as e:  # 키 없음 등: 재조회는 못 해도 30일 넘은 캐시는 지운다
                    error = e
            with conn.transaction(), conn.cursor() as cur:
                cur.executemany(UPDATE_CACHE_SQL, [(lat, lng, g) for g, lat, lng in updates])
                cur.executemany(DELETE_CACHE_SQL, [(g,) for g in deletes])
            print_stats("expire 결과", {"캐시_갱신": len(updates), "캐시_삭제": len(deletes), "핀_NULL": nulled,
                                       **(client.calls if client else {})})
            if error:
                raise error
        with conn.cursor() as cur:
            stats = dict(zip(STAT_KEYS, cur.execute(STATS_SQL).fetchone()))
    lines = end_checks(stats)
    for line in lines:
        print(f"  {line}")
    if any(line.startswith("FAIL") for line in lines):
        raise SystemExit(1)  # 스케줄러가 실패로 보게

if __name__ == "__main__":
    main()
