"""매일 작업(S5, A-10·D-025·D-038): Cloud Scheduler가 하루 한 번 `POST /internal/jobs/daily`로 부른다.

한 작업에서 차례로:
1. DB 깨우기 — 실제 쿼리 한 번(Supabase 무료는 쿼리가 없으면 일시정지).
2. 30일 삭제 — 내 지도 핀 좌표(retrieved_at + 30일) NULL.
3. 구글 위치 30일 캐시 — 27일 넘은 행을 Place Details Essentials(id·location)로 다시 받는다. 한 번에 JOB_REFRESH_LIMIT까지,
   그리고 구글 카운터(`google:place`, LA 자정 하루)에 한 건씩 잡고 남은 몫이 없으면 멈춘다. 404는 캐시 삭제,
   그 밖의 오류는 재조회만 멈춘다. 30일 넘은 행은 재조회하지 못했으면 지운다(30일 넘게 두지 않음).
4. 오래된 rate_limit 행 정리.
대상 계산(refresh_targets)과 SQL은 scripts/expire_cache.py(손으로 돌리는 끝 기준 검사)와 같이 쓴다.
"""
import asyncio
import logging
from datetime import datetime, timedelta
from typing import Protocol

from app import guard

log = logging.getLogger(__name__)

REFRESH_AFTER_DAYS = 27  # [조정] 30일 전에 여유를 두고 재조회
MAX_DAYS = 30            # 구글 서비스 약관 B.14.3·D-025
JOB_REFRESH_LIMIT = 20   # [제안] 하루 재조회 상한(27~30일 사이 3일 × 20 = 60건 ≥ 갤러리 장소 수). 나머지는 사용자 요청 몫
RATE_LIMIT_KEEP_DAYS = 2

DETAILS_URL = "https://places.googleapis.com/v1/places/{pid}"
MASK_DETAILS = "id,location"  # Place Details Essentials

WAKE_SQL = "SELECT count(*) FROM place WHERE active"
CACHE_SQL = "SELECT google_place_id, fetched_at FROM place_geo_cache ORDER BY fetched_at"
UPDATE_CACHE_SQL = "UPDATE place_geo_cache SET lat = %s, lng = %s, fetched_at = now() WHERE google_place_id = %s"
DELETE_CACHE_SQL = "DELETE FROM place_geo_cache WHERE google_place_id = %s"
NULL_PINS_SQL = """
UPDATE mymaps_row SET lat = NULL, lng = NULL
WHERE (lat IS NOT NULL OR lng IS NOT NULL) AND retrieved_at + interval '30 days' <= now()
"""
PURGE_RATE_LIMIT_SQL = "DELETE FROM rate_limit WHERE window_start < %s"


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
    def save_cache(self, updates: list[tuple[str, float, float]], deletes: list[str]) -> None: ...
    def purge_rate_limit(self, before: datetime) -> int: ...


class DbJobStore:
    def __init__(self, url: str | None = None) -> None:
        self._url = url

    def _connect(self):
        from app import db
        return db.connect(self._url)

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
            return [{"google_place_id": g, "fetched_at": f} for g, f in conn.execute(CACHE_SQL)]

    def save_cache(self, updates, deletes) -> None:
        with self._connect() as conn, conn.cursor() as cur:
            cur.executemany(UPDATE_CACHE_SQL, [(lat, lng, g) for g, lat, lng in updates])
            cur.executemany(DELETE_CACHE_SQL, [(g,) for g in deletes])

    def purge_rate_limit(self, before) -> int:
        with self._connect() as conn:
            return conn.execute(PURGE_RATE_LIMIT_SQL, (before,)).rowcount


async def run_daily(store: JobStore, locator: Locator | None, limiter: guard.Limiter, *,
                    place_cap: int, limit: int = JOB_REFRESH_LIMIT) -> dict:
    t = asyncio.to_thread
    now = await t(store.now)
    active = await t(store.wake)
    nulled = await t(store.null_expired_pins)
    targets = refresh_targets(await t(store.cache_rows), now)
    day = guard.la_day_start(now)
    updates, deletes = [], []
    stopped = "no_locator" if targets["refresh"] and not locator else None  # GOOGLE_MODE가 live가 아님
    for r in targets["refresh"][:limit] if locator else []:
        gid = r["google_place_id"]
        if not await t(limiter.take, "google:place", day, 1, place_cap):
            stopped = "google_cap"
            break
        try:
            lat, lng = await locator.get_location(gid)
        except LocationError as e:
            if e.code == 404:
                deletes.append(gid)
                continue
            log.warning("위치 재조회 중단: %s", e)
            stopped = "google_error"
            break
        except Exception:
            log.warning("위치 재조회 중단", exc_info=True)
            stopped = "google_error"
            break
        updates.append((gid, lat, lng))
    done = {g for g, _, _ in updates} | set(deletes)
    deletes += [r["google_place_id"] for r in targets["overdue"] if r["google_place_id"] not in done]
    await t(store.save_cache, updates, deletes)
    purged = await t(store.purge_rate_limit, now - timedelta(days=RATE_LIMIT_KEEP_DAYS))
    return {"places_active": active, "pins_nulled": nulled, "refresh_due": len(targets["refresh"]),
            "refreshed": len(updates), "deleted": len(deletes), "stopped": stopped,
            "rate_limit_purged": purged}
