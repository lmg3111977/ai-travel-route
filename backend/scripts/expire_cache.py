"""구글 위치 30일 캐시 재조회·삭제 + 내 지도 핀 좌표 만료 + 끝 기준 검사 — S2b(D-025·D-038·A-10·A-12).

  python -X utf8 scripts/expire_cache.py --dry-run --sample   → DB·구글 없이 가짜 입력으로 대상·검사 출력
  python -X utf8 scripts/expire_cache.py --dry-run            → DB 읽기만
  python -X utf8 scripts/expire_cache.py [--limit 20]         → 매일 작업(run_daily)을 한 번 돌린 뒤 검사

반영 모드는 매일 작업과 같은 app.jobs.run_daily를 그대로 부른다(구글 카운터 google:place·job:refresh 하루 --limit건,
  서비스 중인 도시 먼저(남은 몫으로 안 켠 도시)·캐시 없는 활성 장소 먼저·추천에 쓰는 장소만 재조회·30일 넘은 행은 못 받으면 삭제·404는 캐시 삭제). 그래서 매일 작업처럼
  내 지도 핀 30일 NULL·폐업 신고 장소 영업 확인(D-068)·오래된 rate_limit 정리·30일 넘은 rec_log 삭제도 같이 한다.
  GOOGLE_MAPS_SERVER_KEY가 없으면 재조회·영업 확인 없이 stopped=no_locator·status_stopped=no_checker(실패로 끝남).
mymaps_row: retrieved_at + 30일이 지나면 lat·lng를 NULL(검색 전이라도). KML 원본 삭제 기한도 출력한다(A-12, 파일은 지우지 않음).
끝 기준 "핀 좌표가 DB에 남지 않음·재적재로 되살아나지 않음"을 PASS/FAIL로 출력한다.
매일 도는 작업은 S5부터 app/jobs.py(POST /internal/jobs/daily)이고 이 스크립트는 손으로 돌리는 검사용이다.
"""
import argparse
import asyncio
import json
from datetime import datetime, timedelta

from ingest_common import BACKEND, env_value, print_stats

# 대상 계산·SQL·반영은 매일 작업(app/jobs.py, S5 Cloud Scheduler)과 같이 쓴다
from app import guard, jobs
from app.status import GooglePlaceStatus
from app.jobs import JOB_CACHE_SQL, MAX_DAYS, MISSING_SQL, REFRESH_AFTER_DAYS, refresh_queue, refresh_targets  # noqa: F401
DEFAULT_LIMIT = jobs.JOB_REFRESH_LIMIT
SAMPLE = BACKEND / "tests" / "fixtures" / "s2b_sample.json"


def pin_expiry_targets(mymaps_rows, now):
    return [r for r in mymaps_rows if r["has_pin"] and r["retrieved_at"] + timedelta(days=MAX_DAYS) <= now]


def reimport_keeps_nulls() -> bool:
    """재적재(import_mymaps_kml)가 이미 있는 행의 좌표를 건드리지 않는지 — NULL로 지운 핀이 되살아나지 않는다.
    D-087부터 기존 행은 비어 있는 unit_code만 채운다."""
    from import_mymaps_kml import UPSERT_SQL

    sql = " ".join(UPSERT_SQL.split())
    conflict = sql.split("ON CONFLICT (map_id, layer, name_norm)", 1)
    return len(conflict) == 2 and conflict[1].strip() == (
        "DO UPDATE SET unit_code = EXCLUDED.unit_code WHERE mymaps_row.unit_code IS NULL")


def end_checks(s):
    def line(ok, text):
        return f"{'PASS' if ok else 'FAIL'} {text}"

    return [
        line(s["searched_with_pin"] == 0, f"검색이 끝난 내 지도 행에 핀 좌표 없음 (남은 {s['searched_with_pin']})"),
        line(s["expired_pins"] == 0, f"가져온 지 30일 지난 핀 좌표 없음 (남은 {s['expired_pins']})"),
        line(s["gallery_with_geom"] == 0, f"갤러리 장소는 geom 없이 구글 캐시만 (geom 있는 행 {s['gallery_with_geom']})"),
        line(s["cache_over_30d"] == 0, f"30일 넘은 구글 위치 캐시 없음 (남은 {s['cache_over_30d']})"),
        line(s["google_cache_without_cache"] == 0,
             f"coord_source=google_cache인데 캐시가 없는 서비스 중 도시의 활성 장소 없음 ({s['google_cache_without_cache']})"),
        line(reimport_keeps_nulls(), "재적재가 지운 핀을 되살리지 않음(import_mymaps_kml 기존 행은 빈 unit_code만 채움)"),
    ]


def apply(store, locator, limiter, place_cap, limit=jobs.JOB_REFRESH_LIMIT, checker=None) -> dict:
    """반영 모드: 매일 작업(run_daily)을 한 번 돌리고 그 결과를 그대로 돌려준다(폐업 신고 영업 확인 포함, D-068)."""
    return asyncio.run(jobs.run_daily(store, locator, limiter, place_cap=place_cap, limit=limit, checker=checker))


def failed(result: dict) -> bool:
    """키가 없어 재조회·영업 확인을 못 한 것도 실패다(확인 없이 rec_log만 정리되면 폐업 신고가 사라짐)."""
    return jobs.needs_attention(result) or result["stopped"] == "no_locator" or result.get("status_stopped") == "no_checker"


def _optional_env(name: str) -> str:
    try:
        return env_value(name)
    except RuntimeError:
        return ""


# ---------- DB ----------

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
  (SELECT count(*) FROM place p JOIN city ci ON ci.code = p.city
     WHERE ci.active AND p.active AND p.coord_source = 'google_cache'
     AND NOT EXISTS (SELECT 1 FROM place_geo_cache c WHERE c.google_place_id = p.google_place_id))
"""
STAT_KEYS = ("searched_with_pin", "expired_pins", "gallery_with_geom", "cache_over_30d",
             "google_cache_without_cache")
KML_DEADLINE_SQL = "SELECT min(retrieved_at) + interval '30 days' FROM mymaps_row"


def sample_input():
    data = json.loads(SAMPLE.read_text(encoding="utf-8"))
    ts = datetime.fromisoformat
    now = ts(data["now"])
    cache = [{**r, "fetched_at": ts(r["fetched_at"])} for r in data["geo_cache"]]
    rows = [{**r, "retrieved_at": ts(r["retrieved_at"])} for r in data["mymaps_rows"]]
    cached = {c["google_place_id"] for c in cache}
    # MISSING_SQL과 같은 기준: 활성(가짜 입력은 모두 서비스 중 도시의 활성 장소)·테마 있음·geom 없음·캐시 없음
    missing = [{"google_place_id": p["google_place_id"]} for p in data["places"]
               if p.get("theme") and not p.get("has_geom")
               and p.get("google_place_id") and p["google_place_id"] not in cached]
    t = refresh_targets(cache, now)
    stats = {"searched_with_pin": sum(r["has_pin"] and r["match_status"] != "pending" for r in rows),
             "expired_pins": len(pin_expiry_targets(rows, now)),
             "gallery_with_geom": sum(bool(p.get("is_community_pick") and p.get("has_geom"))
                                      for p in data["places"]),
             "cache_over_30d": len(t["overdue"]),
             "google_cache_without_cache": sum(p.get("coord_source") == "google_cache"
                                               and p.get("google_place_id") not in cached for p in data["places"])}
    return now, cache, missing, rows, stats


def print_plan(t, missing, pins, limit):
    # 매일 작업(run_daily)과 같은 대기열. 오늘 이미 쓴 job:refresh·google:place 몫은 빼지 않아 최대치다
    n = min(len(refresh_queue(t, missing)), limit)
    print_stats("expire 계획", {"캐시_재조회": len(t["refresh"]), "그중_30일_넘음": len(t["overdue"]),
                               "캐시_없음": len(missing), "핀_NULL": len(pins)})
    print(f"[expire] 예상 호출: Place Details Essentials {n}(최대, 오늘 쓴 몫은 빼지 않음) "
          f"(서비스 중 도시 먼저·캐시 없음 먼저·추천에 안 쓰는 캐시 제외, GetPlace 하루 150, --limit {limit})")


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true", help="구글 호출·DB 쓰기 없이 대상·검사만")
    ap.add_argument("--sample", action="store_true", help="DB 대신 tests/fixtures/s2b_sample.json(가짜 입력)")
    ap.add_argument("--limit", type=int, default=DEFAULT_LIMIT, help="하루 재조회 상한(job:refresh, 매일 작업과 같은 몫)")
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    if args.sample:
        print("[expire] [가짜 입력] tests/fixtures/s2b_sample.json")
        now, cache, missing, rows, stats = sample_input()
        print_plan(refresh_targets(cache, now), missing, pin_expiry_targets(rows, now), args.limit)
        for line in end_checks(stats):
            print(f"  {line}")
        return

    from app.db import connect, database_url

    with connect() as conn:
        with conn.cursor() as cur:
            now = cur.execute("SELECT now()").fetchone()[0]
            cache = [dict(zip(("google_place_id", "fetched_at", "used", "live"), r)) for r in cur.execute(JOB_CACHE_SQL)]
            missing = [dict(zip(("google_place_id", "live"), r)) for r in cur.execute(MISSING_SQL)]
            cols = ("map_id", "layer", "name_norm", "match_status", "retrieved_at", "has_pin")
            rows = [dict(zip(cols, r)) for r in cur.execute(MYMAPS_SQL)]
            kml_deadline = cur.execute(KML_DEADLINE_SQL).fetchone()[0]
        conn.commit()
        t = refresh_targets(cache, now)
        print_plan(t, missing, pin_expiry_targets(rows, now), args.limit)
        if kml_deadline:
            print(f"[expire] data/*.kml 원본 삭제 기한(A-12): {kml_deadline:%Y-%m-%d} (파일은 직접 지움)")
        bad = False
        if not args.dry_run:
            url, key = database_url(), _optional_env("GOOGLE_MAPS_SERVER_KEY")
            place_cap = guard._int_env({"GOOGLE_PLACE_DAILY_CAP": _optional_env("GOOGLE_PLACE_DAILY_CAP")},
                                       "GOOGLE_PLACE_DAILY_CAP", guard.DEFAULT_GOOGLE_PLACE_CAP)
            result = apply(jobs.DbJobStore(url), jobs.GoogleLocator(key) if key else None, guard.DbLimiter(url),
                           place_cap, args.limit, checker=GooglePlaceStatus(key) if key else None)
            print_stats("expire 결과", result)
            bad = failed(result)
        with conn.cursor() as cur:
            stats = dict(zip(STAT_KEYS, cur.execute(STATS_SQL).fetchone()))
    lines = end_checks(stats)
    for line in lines:
        print(f"  {line}")
    if any(line.startswith("FAIL") for line in lines) or bad:
        raise SystemExit(1)  # 실패로 보이게(구글 오류·키 없음·재조회 못 해 지운 행·캐시 없는 활성 장소·잃는 신고 포함)

if __name__ == "__main__":
    main()
