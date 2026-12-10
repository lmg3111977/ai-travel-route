"""매일 작업(S5, A-10·D-025·D-038): Cloud Scheduler가 하루 한 번 `POST /internal/jobs/daily`로 부른다.

한 작업에서 차례로:
1. DB 깨우기 — 실제 쿼리 한 번(Supabase 무료는 쿼리가 없으면 일시정지).
2. 30일 삭제 — 내 지도 핀 좌표(retrieved_at + 30일) NULL.
3. 구글 위치 30일 캐시 — Place Details Essentials(id·location)로 다시 받아 건별로 UPSERT한다. 순서는
   ① 캐시 행이 없는 활성 장소(geom 없음·google_place_id 있음 = 갤러리 장소, 추천에서 빠져 있는 상태) →
   ② 추천에 쓰는 장소의 REFRESH_AFTER_DAYS(20일) 넘은 행을 오래된 것(만료 임박)부터(추천에 안 쓰는 캐시는 재조회하지 않음).
   ①②를 서비스 중인 도시(city.active) 장소로 먼저 하고, 남은 몫으로 안 켠 도시 장소를 같은 순서로 한다(D-085 A안:
   켜기 전 도시도 좌표를 이어 받아 둬서 켤 때 밀리지 않고, 몫이 모자라면 켠 도시가 먼저). city.active 열(0008)이 있는 DB가 필요하다.
   하루 JOB_REFRESH_LIMIT건(rate_limit `job:refresh`, LA 자정 하루)과
   구글 카운터(`google:place`)에 한 건씩 잡고, 남은 몫이 없거나 전체 시간 예산(JOB_BUDGET_S)을 넘기면 멈춘다.
   404는 캐시 삭제, 그 밖의 오류는 재조회만 멈춘다. 30일 넘은 행은 재조회하지 못했으면 지운다(30일 넘게 두지 않음).
4. 폐업 신고 장소 확인(D-068): 신고(`feedback` report·closed)가 들어온 활성 장소와, 임시 휴업으로 숨긴 지 30일 넘은
   장소만 Place Details `businessStatus`(Pro)로 확인한다. 하루 JOB_STATUS_LIMIT건(rate_limit `job:status`)·`google:place`
   카운터 안. 결과는 우리 판단만 `place_check`에 남기고(구글 값은 저장 안 함, D-025) 확인 뒤 30일 안 같은 장소 신고로는
   다시 부르지 않는다. 영구 폐업 → active=false, 임시 휴업 → active=false(30일 뒤 다시 확인해 영업 중이면 active=true),
   구글 404·place_id 없음은 사람이 판단(status_review). 신고는 rec_log를 지우면 같이 지워지므로 6번보다 먼저 하고,
   확인 뒤 들어온 신고는 place_check.reported_again 표시로 남긴다. 실제로는 3번(위치 재조회) 앞에서 돈다(시간 예산을 먼저 씀).
5. 오래된 rate_limit 행 정리.
6. rec_log 보존 30일(L3b, D-057): 만든 지 30일 넘은 행(is_test 포함)을 지운다. 정확히 30일은 남긴다.
   바꾸기(R2b)는 24시간 안, R4 운영 지표는 기본 7일 안 행만 읽어 겹치지 않는다.
서비스 중인 도시에서 지워진 overdue 행이 있거나 끝난 뒤에도 캐시 없는 활성 장소가 남으면 needs_attention → 엔드포인트가 502로 답해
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

# [제안] D-085 전국 적재 대비(2026-12-10): 27일·20건 → 20일·60건. 근거:
#  - 같은 날 받은 캐시도 20~30일 사이 10일 × 60건 = 600건까지 제때 재조회(전: 3일 × 20 = 60건, 운영 실측 122행이 이미 넘음).
#    날짜가 흩어지면 장소마다 20일쯤에 한 번이라 1,200건(60 × 20)까지.
#  - 월 호출 상한 60 × 31 = 1,860건 ≤ Place Details Essentials 월 무료 10,000건(SKU 6E05-E1C3-8D85, 공식 가격표
#    https://developers.google.com/maps/billing-and-pricing/pricing "Free Usage Cap", 2026-12-10 확인).
#  - 하루 google:place 카운터(GOOGLE_PLACE_DAILY_CAP 기본 150) 중 60 + 영업 확인 JOB_STATUS_LIMIT 20 = 80. 남는 70건은
#    같은 날 손 실행(expire_cache.py)과 콘솔 GetPlace 일일 쿼터 150을 함께 쓸 수 있는 브라우저 지도 고르기(D-081) 몫 [추정].
#  - 시간: 영업 확인 몫 30초를 빼도 60초에 60건(건당 1초 안). 넘으면 time_budget으로 멈추고 다음 날 이어서.
REFRESH_AFTER_DAYS = 20  # [제안] 30일 전 10일 창에서 재조회
MAX_DAYS = 30            # 구글 서비스 약관 B.14.3·D-025
JOB_REFRESH_LIMIT = 60   # [제안] 하루 재조회 상한(위 근거)
JOB_REFRESH_KEY = "job:refresh"  # 하루 상한 카운터(LA 자정, google:place와 같은 창)
JOB_BUDGET_S = 90.0      # [제안] 재조회 전체 시간 예산(Scheduler attempt-deadline 120초 안)
RATE_LIMIT_KEEP_DAYS = 2
JOB_STATUS_LIMIT = 20    # [제안] D-068 하루 영업 확인 상한(신고 장소). 한 달 호출은 활성 장소 수 이하(30일 재확인 없음)
JOB_STATUS_KEY = "job:status"
JOB_STATUS_BUDGET_S = 30.0  # [제안] 영업 확인 시간 몫(JOB_BUDGET_S 안). 나머지는 위치 재조회에 남긴다
CHECK_AGAIN_DAYS = 30    # [조정] D-068 확인 뒤 같은 장소를 다시 확인하지 않는 기간·임시 휴업 재확인 시점(SQL의 30 days와 같게)
REC_LOG_KEEP_DAYS = 30   # D-057 민규 결정(최소 24시간 — 바꾸기 R2b — 이고 R4 집계 기간 이상)

DETAILS_URL = "https://places.googleapis.com/v1/places/{pid}"
MASK_DETAILS = "id,location"  # Place Details Essentials

WAKE_SQL = "SELECT count(*) FROM place WHERE active"
# 매일 작업용: used = 추천이 이 캐시로 좌표를 얻는 장소(활성·테마 있음·geom 없음)가 있는지,
# live = 그중 서비스 중인 도시(city.active) 장소가 있는지(D-085, 먼저 재조회하고 실패 판단에 쓴다)
JOB_CACHE_SQL = """
SELECT c.google_place_id, c.fetched_at,
       EXISTS (SELECT 1 FROM place p WHERE p.google_place_id = c.google_place_id
               AND p.active AND p.theme IS NOT NULL AND p.geom IS NULL) AS used,
       EXISTS (SELECT 1 FROM place p JOIN city ci ON ci.code = p.city WHERE p.google_place_id = c.google_place_id
               AND ci.active AND p.active AND p.theme IS NOT NULL AND p.geom IS NULL) AS live
FROM place_geo_cache c ORDER BY c.fetched_at
"""
# 추천 SQL(repo.PLACES_SQL)이 좌표를 못 얻는 활성 장소: geom 없음 + 캐시 행 없음. 서비스 중인 도시 먼저
MISSING_SQL = """
SELECT p.google_place_id, ci.active AS live FROM place p
JOIN city ci ON ci.code = p.city
LEFT JOIN place_geo_cache c ON c.google_place_id = p.google_place_id
WHERE p.active AND p.theme IS NOT NULL AND p.geom IS NULL AND p.google_place_id IS NOT NULL
  AND c.google_place_id IS NULL
ORDER BY ci.active DESC, p.id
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
# D-068: 확인 뒤 들어온 폐업 신고는 표시만 남긴다(신고 행은 rec_log와 30일 뒤 지워지므로, 30일 기다리는 동안 잃지 않게).
MARK_REPORTED_SQL = """
UPDATE place_check c SET reported_again = true
WHERE NOT c.reported_again AND EXISTS (
    SELECT 1 FROM feedback f WHERE f.place_id = c.place_id AND f.kind = 'report' AND f.reason = 'closed'
      AND f.created_at > c.checked_at)
"""
# 확인할 장소 — 활성이고 (확인한 적 없는데 폐업 신고 있음 | 확인 뒤 다시 신고됐고 30일 지남),
# 그리고 임시 휴업으로 숨긴 지 30일 넘은 장소. 병합된 장소는 빼고, 오래 기다린 것부터.
REPORT_TARGETS_SQL = """
SELECT p.id, p.google_place_id, COALESCE(c.outcome = 'hidden_temp' AND NOT p.active, false) AS recheck,
       CASE WHEN c.place_id IS NULL THEN (  -- 첫 신고: rec_log 정리로 신고가 지워지는 시점(가장 늦은 추천 기록)
           SELECT max(l.created_at) FROM feedback f JOIN rec_log l ON l.id = f.rec_id
           WHERE f.place_id = p.id AND f.kind = 'report' AND f.reason = 'closed') END AS rec_at
FROM place p LEFT JOIN place_check c ON c.place_id = p.id
WHERE p.merged_into IS NULL AND (
    (p.active AND c.place_id IS NULL AND EXISTS (
        SELECT 1 FROM feedback f WHERE f.place_id = p.id AND f.kind = 'report' AND f.reason = 'closed'))
    OR (p.active AND c.reported_again AND c.checked_at < now() - interval '30 days')
    OR (NOT p.active AND c.outcome = 'hidden_temp' AND c.checked_at < now() - interval '30 days'))
ORDER BY c.checked_at NULLS FIRST, p.id
"""
SAVE_CHECK_SQL = """
INSERT INTO place_check (place_id, checked_at, outcome) VALUES (%s, now(), %s)
ON CONFLICT (place_id) DO UPDATE SET checked_at = now(), outcome = EXCLUDED.outcome, reported_again = false
"""
SET_ACTIVE_SQL = "UPDATE place SET active = %s, updated_at = now() WHERE id = %s"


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
    def missing_place_ids(self) -> list[dict]: ...
    def upsert_cache(self, gid: str, lat: float, lng: float) -> None: ...
    def delete_cache(self, gids: list[str]) -> None: ...
    def purge_rate_limit(self, before: datetime) -> int: ...
    def purge_rec_log(self, before: datetime) -> int: ...
    def report_targets(self) -> list[dict]: ...
    def save_check(self, place_id: str, outcome: str, active: bool | None) -> None: ...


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
            return [{"google_place_id": g, "fetched_at": f, "used": u, "live": v}
                    for g, f, u, v in conn.execute(JOB_CACHE_SQL)]

    def missing_place_ids(self) -> list[dict]:
        with self._connect() as conn:
            return [{"google_place_id": g, "live": v} for g, v in conn.execute(MISSING_SQL)]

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

    def report_targets(self) -> list[dict]:
        with self._connect() as conn:  # 표시를 먼저 남기고 대상을 읽는다(한 트랜잭션)
            conn.execute(MARK_REPORTED_SQL)
            return [{"place_id": p, "google_place_id": g, "recheck": r, "rec_at": a}
                    for p, g, r, a in conn.execute(REPORT_TARGETS_SQL)]

    def save_check(self, place_id, outcome, active) -> None:
        with self._connect() as conn:  # 기록과 활성 바꾸기를 한 트랜잭션으로
            conn.execute(SAVE_CHECK_SQL, (place_id, outcome))
            if active is not None:
                conn.execute(SET_ACTIVE_SQL, (active, place_id))


def _used(r) -> bool:
    return r.get("used", True)


def _live(r) -> bool:
    """서비스 중인 도시(city.active) 장소인지. 값이 없으면 서비스 중으로 본다."""
    return r.get("live", True)


def refresh_queue(targets, missing):
    """재조회 순서(매일 작업·expire_cache 계획 공용): 서비스 중인 도시의 캐시 없음 → 그 도시 만료 임박 순 →
    남은 몫으로 안 켠 도시의 캐시 없음 → 그 도시 만료 임박 순(D-085 A안).
    추천에 안 쓰는 캐시(비활성·병합 장소)는 몫이 남아도 재조회하지 않고 30일이 지나면 지운다
    (다시 쓰이면 캐시 없음으로 먼저 받는다)."""
    due = [r for r in targets["refresh"] if _used(r)]
    order = [m for m in missing if _live(m)] + [r for r in due if _live(r)]
    order += [m for m in missing if not _live(m)] + [r for r in due if not _live(r)]
    return list(dict.fromkeys(r["google_place_id"] for r in order))


def needs_attention(result: dict) -> bool:
    """Cloud Scheduler가 실패로 봐야 하는 결과: 구글 오류(위치·영업 확인), 재조회 못 해 지운 30일 초과 행, 남은 캐시 없는 활성 장소.
    지운 행·남은 장소는 서비스 중인 도시 것만 센다(안 켠 도시는 남은 몫으로 받으므로 밀려도 실패가 아님)."""
    return (result["stopped"] == "google_error" or result.get("status_stopped") == "google_error"
            or result.get("status_lost") or result["overdue_dropped"] > 0 or result["missing_left"] > 0)


def check_outcome(status: str, recheck: bool) -> tuple[str, bool | None, bool]:
    """구글 businessStatus → (우리 판단, active 바꿀 값 또는 None, 사람이 볼지).
    상태가 없는 곳(관광지 등)은 영업 중으로 본다. 되살리기는 OPERATIONAL일 때만 하고, 숨긴 장소의 값 없음과
    모르는 값은 확인 못 한 것으로 보아 그대로 둔다(숨긴 장소는 hidden_temp 유지 → 30일 뒤 재확인)."""
    if status == "NOT_FOUND":
        return "gone", None, True
    if status == "CLOSED_PERMANENTLY":
        return "deactivated", False, False
    if status == "CLOSED_TEMPORARILY":
        return "hidden_temp", False, False
    if status == "OPERATIONAL" or (status == "" and not recheck):
        return "kept", (True if recheck else None), False
    return ("hidden_temp" if recheck else "kept"), None, True


async def check_reported(store: JobStore, checker, limiter: guard.Limiter, day, *, place_cap: int, limit: int,
                         deadline: float, purge_before: datetime) -> dict:
    """4번 단계(D-068). 대상을 읽고 한 곳씩 카운터를 잡아 확인·기록한다(건별 저장).
    다 못 본 첫 신고 중 오늘 rec_log 정리(purge_before)로 지워질 것은 status_lost로 센다(502, 신고가 사라지므로)."""
    t = asyncio.to_thread
    out = {"status_checked": 0, "status_changed": [], "status_review": [], "status_stopped": None,
           "status_error_place": None, "status_lost": []}
    if checker is None:
        out["status_stopped"] = "no_checker"  # GOOGLE_MODE가 live가 아님
        return out
    targets = await t(store.report_targets)
    done = 0
    for tg in targets:
        pid, gid = tg["place_id"], tg["google_place_id"]
        if not gid:
            await t(store.save_check, pid, "no_google_id", None)
            out["status_review"].append(pid)
            done += 1
            continue
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            out["status_stopped"] = "time_budget"
            break
        if not await t(limiter.take, JOB_STATUS_KEY, day, 1, limit):
            out["status_stopped"] = "job_limit"
            break
        if not await t(limiter.take, "google:place", day, 1, place_cap):
            await t(limiter.give_back, JOB_STATUS_KEY, day, 1)
            out["status_stopped"] = "google_cap"
            break
        try:
            status = await asyncio.wait_for(checker.check(gid), timeout=remaining)
        except TimeoutError:
            out["status_stopped"] = "time_budget"
            break
        except Exception:
            log.warning("영업 확인 중단(%s)", pid, exc_info=True)
            out["status_stopped"], out["status_error_place"] = "google_error", pid
            break
        out["status_checked"] += 1
        outcome, active, review = check_outcome(status, tg["recheck"])
        await t(store.save_check, pid, outcome, active)
        done += 1
        if review:
            out["status_review"].append(pid)
        elif active is True:
            out["status_changed"].append({"place_id": pid, "outcome": "reactivated"})
        elif outcome == "deactivated" or (active is False and not tg["recheck"]):
            out["status_changed"].append({"place_id": pid, "outcome": outcome})
    # 신고 행은 이번 정리로 지워져 자동 재확인이 안 되므로 장소 id를 남긴다(사람이 확인)
    out["status_lost"] = [tg["place_id"] for tg in targets[done:] if tg.get("rec_at") and tg["rec_at"] < purge_before]
    if out["status_changed"]:
        log.info("영업 확인으로 바꾼 장소: %s", out["status_changed"])  # 되돌리기용 목록
    return out


async def run_daily(store: JobStore, locator: Locator | None, limiter: guard.Limiter, *,
                    place_cap: int, limit: int = JOB_REFRESH_LIMIT, budget_s: float = JOB_BUDGET_S,
                    checker=None, status_limit: int = JOB_STATUS_LIMIT) -> dict:
    t = asyncio.to_thread
    deadline = time.monotonic() + budget_s
    now = await t(store.now)
    active = await t(store.wake)
    nulled = await t(store.null_expired_pins)
    targets = refresh_targets(sorted(await t(store.cache_rows), key=lambda r: r["fetched_at"]), now)
    missing = await t(store.missing_place_ids)
    queue = refresh_queue(targets, missing)
    day = guard.la_day_start(now)
    # 영업 확인(하루 최대 20건)을 위치 재조회보다 먼저: 재조회가 시간 예산을 다 써도 신고 확인이 밀리지 않게
    status = await check_reported(store, checker, limiter, day, place_cap=place_cap, limit=status_limit,
                                  deadline=min(deadline, time.monotonic() + JOB_STATUS_BUDGET_S),
                                  purge_before=now - timedelta(days=REC_LOG_KEEP_DAYS))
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
    dropped = [r for r in leftover if _used(r) and _live(r)]  # 서비스 중 추천 장소의 좌표를 잃은 경우만 실패
    await t(store.delete_cache, deletes)
    missing_left = sum(_live(m) for m in await t(store.missing_place_ids))
    purged = await t(store.purge_rate_limit, now - timedelta(days=RATE_LIMIT_KEEP_DAYS))
    rec_purged = await t(store.purge_rec_log, now - timedelta(days=REC_LOG_KEEP_DAYS))
    return {"places_active": active, "pins_nulled": nulled, "refresh_due": len(targets["refresh"]),
            "missing": len(missing), "refreshed": len(refreshed), "deleted": len(deletes),
            "overdue_dropped": len(dropped), "missing_left": missing_left, "gone": gone, "stopped": stopped,
            "rate_limit_purged": purged, "rec_log_purged": rec_purged, **status}
