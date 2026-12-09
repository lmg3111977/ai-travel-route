"""매일 작업(S5, A-10·D-025·D-038): Cloud Scheduler가 하루 한 번 `POST /internal/jobs/daily`로 부른다.

한 작업에서 차례로:
1. DB 깨우기 — 실제 쿼리 한 번(Supabase 무료는 쿼리가 없으면 일시정지).
2. 30일 삭제 — 내 지도 핀 좌표(retrieved_at + 30일) NULL.
3. 구글 위치 30일 캐시 — Place Details Essentials(id·location)로 다시 받아 건별로 UPSERT한다. 순서는
   ① 캐시 행이 없는 활성 장소(geom 없음·google_place_id 있음 = 갤러리 장소, 추천에서 빠져 있는 상태) →
   ② 추천에 쓰는 장소의 27일 넘은 행을 오래된 것(만료 임박)부터(추천에 안 쓰는 캐시는 재조회하지 않음).
   하루 JOB_REFRESH_LIMIT건(rate_limit `job:refresh`, LA 자정 하루)과
   구글 카운터(`google:place`)에 한 건씩 잡고, 남은 몫이 없거나 전체 시간 예산(JOB_BUDGET_S)을 넘기면 멈춘다.
   404는 캐시 삭제, 그 밖의 오류는 재조회만 멈춘다. 30일 넘은 행은 재조회하지 못했으면 지운다(30일 넘게 두지 않음).
4. 오래된 rate_limit 행 정리.
5. rec_log 보존 30일(L3b, D-057): 만든 지 30일 넘은 행(is_test 포함)을 지운다. 정확히 30일은 남긴다.
   바꾸기(R2b)는 24시간 안, R4 운영 지표는 기본 7일 안 행만 읽어 겹치지 않는다.
지워진 overdue 행이 있거나 끝난 뒤에도 캐시 없는 활성 장소가 남으면 needs_attention → 엔드포인트가 502로 답해
Cloud Scheduler 실패로 보인다(다음 날 작업이 ①부터 다시 받는다).
scripts/expire_cache.py(손으로 돌리는 끝 기준 검사)는 대상 계산(refresh_targets)·SQL 일부를 같이 쓰고,
반영 모드는 run_daily를 그대로 부른다.
"""
import asyncio
import logging
import time
from datetime import datetime, timedelta
from typing import Protocol

from app import guard

log = logging.getLogger(__name__)

REFRESH_AFTER_DAYS = 27  # [조정] 30일 전에 여유를 두고 재조회
MAX_DAYS = 30            # 구글 서비스 약관 B.14.3·D-025
JOB_REFRESH_LIMIT = 20   # [제안] 하루 재조회 상한(27~30일 사이 3일 × 20 = 60건 ≥ 갤러리 장소 수). 나머지는 사용자 요청 몫
JOB_REFRESH_KEY = "job:refresh"  # 하루 상한 카운터(LA 자정, google:place와 같은 창)
JOB_BUDGET_S = 90.0      # [제안] 재조회 전체 시간 예산(Scheduler attempt-deadline 120초 안)
RATE_LIMIT_KEEP_DAYS = 2
REC_LOG_KEEP_DAYS = 30   # D-057 민규 결정(최소 24시간 — 바꾸기 R2b — 이고 R4 집계 기간 이상)

DETAILS_URL = "https://places.googleapis.com/v1/places/{pid}"
MASK_DETAILS = "id,location"  # Place Details Essentials

WAKE_SQL = "SELECT count(*) FROM place WHERE active"
# 매일 작업용: used = 추천이 이 캐시로 좌표를 얻는 장소(활성·테마 있음·geom 없음)가 있는지
JOB_CACHE_SQL = """
SELECT c.google_place_id, c.fetched_at,
       EXISTS (SELECT 1 FROM place p WHERE p.google_place_id = c.google_place_id
               AND p.active AND p.theme IS NOT NULL AND p.geom IS NULL) AS used
FROM place_geo_cache c ORDER BY c.fetched_at
"""
# 추천 SQL(repo.PLACES_SQL)이 좌표를 못 얻는 활성 장소: geom 없음 + 캐시 행 없음
MISSING_SQL = """
SELECT p.google_place_id FROM place p
LEFT JOIN place_geo_cache c ON c.google_place_id = p.google_place_id
WHERE p.active AND p.theme IS NOT NULL AND p.geom IS NULL AND p.google_place_id IS NOT NULL
  AND c.google_place_id IS NULL
ORDER BY p.id
"""
UPDATE_CACHE_SQL = "UPDATE place_geo_cache SET lat = %s, lng = %s, fetched_at = now() WHERE google_place_id = %s"
UPSERT_CACHE_SQL = """
INSERT INTO place_geo_cache (google_place_id, lat, lng, fetched_at) VALUES (%s, %s, %s, now())
ON CONFLICT (google_place_id) DO UPDATE SET lat = EXCLUDED.lat, lng = EXCLUDED.lng, fetched_at = now()
"""
DELETE_CACHE_SQL = "DELETE FROM place_geo_cache WHERE google_place_id = %s"
NULL_PINS_SQL = """
UPDATE mymaps_row SET lat = NULL, lng = NULL
WHERE (lat IS NOT NULL OR lng IS NOT NULL) AND retrieved_at + interval '30 days' <= now()
"""
PURGE_RATE_LIMIT_SQL = "DELETE FROM rate_limit WHERE window_start < %s"
PURGE_REC_LOG_SQL = "DELETE FROM rec_log WHERE created_at < %s"


def refresh_targets(cache_rows, now):
    refresh = [r for r in cache_rows if now - r["fetched_at"] > timedelta(days=REFRESH_AFTER_DAYS)]
    overdue = [r for r in refresh if now - r["fetched_at"] > timedelta(days=MAX_DAYS)]
    return {"refresh": refresh, "overdue": overdue}


class LocationError(RuntimeError):
    def __init__(self, code: int, status: str = ""):
        super().__init__(f"Places API 오류 {code} {status}".strip())
        self.code = code


class Locator(Protocol):
    async def get_location(self, pid: str) -> tuple[float, float]: ...


class GoogleLocator:
    def __init__(self, api_key: str, timeout_s: float = 10.0, client=None) -> None:
        import httpx2

        self._key = api_key
        self._client = client or httpx2.AsyncClient(timeout=timeout_s)

    async def get_location(self, pid: str) -> tuple[float, float]:
        r = await self._client.get(DETAILS_URL.format(pid=pid),
                                   headers={"X-Goog-Api-Key": self._key, "X-Goog-FieldMask": MASK_DETAILS})
        if r.status_code != 200:
            raise LocationError(r.status_code)
        loc = r.json()["location"]
        return loc["latitude"], loc["longitude"]


class JobStore(Protocol):
    def now(self) -> datetime: ...
    def wake(self) -> int: ...
    def null_expired_pins(self) -> int: ...
    def cache_rows(self) -> list[dict]: ...
    def missing_place_ids(self) -> list[str]: ...
    def upsert_cache(self, gid: str, lat: float, lng: float) -> None: ...
    def delete_cache(self, gids: list[str]) -> None: ...
    def purge_rate_limit(self, before: datetime) -> int: ...
    def purge_rec_log(self, before: datetime) -> int: ...


class DbJobStore:
    def __init__(self, url: str | None = None) -> None:
        self._url = url

    def _connect(self):
        from app import db
        return db.connection(self._url)

    def now(self) -> datetime:
        with self._connect() as conn:
            return conn.execute("SELECT now()").fetchone()[0]

    def wake(self) -> int:
        with self._connect() as conn:
            return conn.execute(WAKE_SQL).fetchone()[0]

    def null_expired_pins(self) -> int:
        with self._connect() as conn:
            return conn.execute(NULL_PINS_SQL).rowcount

    def cache_rows(self) -> list[dict]:
        with self._connect() as conn:
            return [{"google_place_id": g, "fetched_at": f, "used": u} for g, f, u in conn.execute(JOB_CACHE_SQL)]

    def missing_place_ids(self) -> list[str]:
        with self._connect() as conn:
            return [g for (g,) in conn.execute(MISSING_SQL)]

    def upsert_cache(self, gid, lat, lng) -> None:
        with self._connect() as conn:
            conn.execute(UPSERT_CACHE_SQL, (gid, lat, lng))

    def delete_cache(self, gids) -> None:
        if not gids:
            return
        with self._connect() as conn, conn.cursor() as cur:
            cur.executemany(DELETE_CACHE_SQL, [(g,) for g in gids])

    def purge_rate_limit(self, before) -> int:
        with self._connect() as conn:
            return conn.execute(PURGE_RATE_LIMIT_SQL, (before,)).rowcount

    def purge_rec_log(self, before) -> int:
        with self._connect() as conn:
            return conn.execute(PURGE_REC_LOG_SQL, (before,)).rowcount


def _used(r) -> bool:
    return r.get("used", True)


def refresh_queue(targets, missing):
    """재조회 순서(매일 작업·expire_cache 계획 공용): 캐시 없음 → 추천에 쓰는 장소의 만료 임박 순.
    추천에 안 쓰는 캐시(비활성·병합 장소)는 몫이 남아도 재조회하지 않고 30일이 지나면 지운다
    (다시 쓰이면 캐시 없음으로 먼저 받는다)."""
    return list(dict.fromkeys(missing + [r["google_place_id"] for r in targets["refresh"] if _used(r)]))


def needs_attention(result: dict) -> bool:
    """Cloud Scheduler가 실패로 봐야 하는 결과: 구글 오류, 재조회 못 해 지운 30일 초과 행, 남은 캐시 없는 활성 장소."""
    return result["stopped"] == "google_error" or result["overdue_dropped"] > 0 or result["missing_left"] > 0


async def run_daily(store: JobStore, locator: Locator | None, limiter: guard.Limiter, *,
                    place_cap: int, limit: int = JOB_REFRESH_LIMIT, budget_s: float = JOB_BUDGET_S) -> dict:
    t = asyncio.to_thread
    deadline = time.monotonic() + budget_s
    now = await t(store.now)
    active = await t(store.wake)
    nulled = await t(store.null_expired_pins)
    targets = refresh_targets(sorted(await t(store.cache_rows), key=lambda r: r["fetched_at"]), now)
    missing = await t(store.missing_place_ids)
    queue = refresh_queue(targets, missing)
    day = guard.la_day_start(now)
    refreshed, deletes = set(), []
    stopped = "no_locator" if queue and not locator else None  # GOOGLE_MODE가 live가 아님
    for gid in queue if locator else []:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            stopped = "time_budget"
            break
        if not await t(limiter.take, JOB_REFRESH_KEY, day, 1, limit):
            stopped = "job_limit"
            break
        if not await t(limiter.take, "google:place", day, 1, place_cap):
            await t(limiter.give_back, JOB_REFRESH_KEY, day, 1)
            stopped = "google_cap"
            break
        try:
            lat, lng = await asyncio.wait_for(locator.get_location(gid), timeout=remaining)
        except LocationError as e:
            if e.code == 404:  # 구글에서 사라진 장소: 캐시는 지우고, 장소 비활성화는 사람이 한다(gone에 이름)
                deletes.append(gid)
                continue
            log.warning("위치 재조회 중단: %s", e)
            stopped = "google_error"
            break
        except TimeoutError:
            stopped = "time_budget"
            break
        except Exception:
            log.warning("위치 재조회 중단", exc_info=True)
            stopped = "google_error"
            break
        await t(store.upsert_cache, gid, lat, lng)  # 건별 저장: 중간에 끊겨도 받은 것은 남는다
        refreshed.add(gid)
    done = refreshed | set(deletes)
    leftover = [r for r in targets["overdue"] if r["google_place_id"] not in done]
    gone = list(deletes)
    deletes += [r["google_place_id"] for r in leftover]
    dropped = [r for r in leftover if _used(r)]  # 추천에 쓰는 장소의 좌표를 잃은 경우만 실패로 본다
    await t(store.delete_cache, deletes)
    missing_left = len(await t(store.missing_place_ids))
    purged = await t(store.purge_rate_limit, now - timedelta(days=RATE_LIMIT_KEEP_DAYS))
    rec_purged = await t(store.purge_rec_log, now - timedelta(days=REC_LOG_KEEP_DAYS))
    return {"places_active": active, "pins_nulled": nulled, "refresh_due": len(targets["refresh"]),
            "missing": len(missing), "refreshed": len(refreshed), "deleted": len(deletes),
            "overdue_dropped": len(dropped), "missing_left": missing_left, "gone": gone, "stopped": stopped,
            "rate_limit_purged": purged, "rec_log_purged": rec_purged}
