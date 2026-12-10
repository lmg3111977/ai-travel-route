"""S5 매일 작업(POST /internal/jobs/daily) 시험: 공유 비밀 인증, DB 깨우기, 30일 삭제, 구글 위치 재조회 상한. DB·구글 없음."""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import guard, jobs, main

NOW = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)


def days_ago(n):
    return NOW - timedelta(days=n)


class FakeStore:
    def __init__(self, cache, missing=()):
        self.cache = cache
        # 캐시 행이 없는 활성 장소: google_place_id 문자열(서비스 중 도시) 또는 {"google_place_id", "live"}
        self.missing = [m if isinstance(m, dict) else {"google_place_id": m} for m in missing]
        self.woke = 0
        self.updates, self.deletes = [], []
        self.purged_before = None
        self.rec_logs = []   # rec_log.created_at 목록

    @property
    def saved(self):
        return (self.updates, self.deletes) if self.updates or self.deletes else None

    def now(self):
        return NOW

    def wake(self):
        self.woke += 1
        return 124

    def null_expired_pins(self):
        return 3

    def cache_rows(self):
        return list(self.cache)

    def missing_place_ids(self):
        cached = {r["google_place_id"] for r in self.cache}
        return [m for m in self.missing if m["google_place_id"] not in cached]

    def upsert_cache(self, gid, lat, lng):   # 건별 저장(INSERT … ON CONFLICT)
        self.updates.append((gid, lat, lng))
        self.cache = [r for r in self.cache if r["google_place_id"] != gid]
        self.cache.append({"google_place_id": gid, "fetched_at": NOW})

    def delete_cache(self, gids):
        self.deletes += list(gids)
        self.cache = [r for r in self.cache if r["google_place_id"] not in set(gids)]

    def purge_rate_limit(self, before):
        self.purged_before = before
        return 7

    def purge_rec_log(self, before):   # DbJobStore와 같은 비교(created_at < before)
        self.rec_purged_before = before
        old = [r for r in self.rec_logs if r < before]
        self.rec_logs = [r for r in self.rec_logs if not r < before]
        return len(old)


class FakeLocator:
    def __init__(self, gone=(), fail_after=None, delay=0.0):
        self.gone, self.fail_after, self.delay, self.calls = set(gone), fail_after, delay, []

    async def get_location(self, pid):
        self.calls.append(pid)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail_after is not None and len(self.calls) > self.fail_after:
            raise jobs.LocationError(429, "quota")
        if pid in self.gone:
            raise jobs.LocationError(404, "NOT_FOUND")
        return 34.6, 135.5


def cache(n_due, n_overdue=0, n_fresh=1):
    rows = [{"google_place_id": f"fresh{i}", "fetched_at": days_ago(1)} for i in range(n_fresh)]
    rows += [{"google_place_id": f"due{i}", "fetched_at": days_ago(28)} for i in range(n_due)]
    rows += [{"google_place_id": f"old{i}", "fetched_at": days_ago(31)} for i in range(n_overdue)]
    return rows


def run(store, locator, limiter=None, **kw):
    return asyncio.run(jobs.run_daily(store, locator, limiter or guard.MemoryLimiter(), **kw))


def test_daily_job_wakes_db_refreshes_and_deletes():
    store = FakeStore(cache(n_due=2, n_overdue=1))
    loc = FakeLocator(gone={"due1"})
    out = run(store, loc, place_cap=150)
    assert store.woke == 1 and out["places_active"] == 124
    assert out["pins_nulled"] == 3
    assert loc.calls == ["old0", "due0", "due1"]        # 만료 임박(오래된 것) 순
    updates, deletes = store.saved
    assert [u[0] for u in updates] == ["old0", "due0"]
    assert deletes == ["due1"]                           # 구글에서 사라진 장소는 캐시 삭제
    assert store.purged_before == NOW - timedelta(days=jobs.RATE_LIMIT_KEEP_DAYS)
    assert out["rate_limit_purged"] == 7
    assert out["rec_log_purged"] == 0
    assert not jobs.needs_attention(out)


def test_missing_cache_is_recreated_first():
    """캐시 행이 없는(지워진) 활성 갤러리 장소를 다시 받아 UPSERT로 만든다 — 추천에서 영구히 빠지지 않게."""
    store = FakeStore(cache(n_due=1), missing=["gone0", "gone1"])
    loc = FakeLocator()
    out = run(store, loc, place_cap=150)
    assert loc.calls == ["gone0", "gone1", "due0"]      # 캐시 없음 → 만료 임박 순
    assert [u[0] for u in store.updates] == ["gone0", "gone1", "due0"]
    assert out["missing"] == 2 and out["missing_left"] == 0 and out["refreshed"] == 3
    assert not jobs.needs_attention(out)


def test_missing_left_is_reported_as_failure():
    store = FakeStore(cache(n_due=0), missing=[f"gone{i}" for i in range(5)])
    out = run(store, FakeLocator(), place_cap=150, limit=2)
    assert out["missing_left"] == 3
    assert jobs.needs_attention(out)


def test_refresh_respects_job_limit_and_deletes_overdue_left_over():
    store = FakeStore(cache(n_due=0, n_overdue=5))
    loc = FakeLocator()
    out = run(store, loc, place_cap=150, limit=2)
    assert len(loc.calls) == 2
    updates, deletes = store.saved
    assert len(updates) == 2 and len(deletes) == 3       # 30일 넘었는데 못 한 것은 지운다(30일 넘게 두지 않음)
    assert out["refreshed"] == 2 and out["deleted"] == 3
    assert out["overdue_dropped"] == 3 and out["stopped"] == "job_limit"
    assert jobs.needs_attention(out)                     # 지운 행이 있으면 스케줄러가 실패로 본다


def test_refresh_limits_stay_in_free_tier_and_daily_counter():
    """D-085 [제안] 상한·창: 월 호출 ≤ Place Details Essentials 월 무료 10,000건, 하루 google:place 카운터 안,
    같은 날 받은 운영 캐시(2026-12-10 실측 122행)를 창 안에 다 재조회."""
    assert jobs.JOB_REFRESH_LIMIT * 31 <= 10_000
    assert jobs.JOB_REFRESH_LIMIT + jobs.JOB_STATUS_LIMIT < guard.DEFAULT_GOOGLE_PLACE_CAP
    assert jobs.JOB_REFRESH_LIMIT * (jobs.MAX_DAYS - jobs.REFRESH_AFTER_DAYS) >= 122


def test_job_limit_is_per_day_not_per_run():
    lim = guard.MemoryLimiter()
    day = guard.la_day_start(NOW)
    first = FakeLocator()
    run(FakeStore(cache(n_due=3)), first, limiter=lim, place_cap=150, limit=2)
    second = FakeLocator()
    out = run(FakeStore(cache(n_due=3)), second, limiter=lim, place_cap=150, limit=2)
    assert len(first.calls) == 2 and second.calls == []  # 같은 날 다시 돌려도 더 부르지 않는다
    assert out["stopped"] == "job_limit"
    assert lim.count(jobs.JOB_REFRESH_KEY, day) == 2


def test_refresh_stops_at_google_counter_and_counts_calls():
    lim = guard.MemoryLimiter()
    day = guard.la_day_start(NOW)
    assert lim.take("google:place", day, 148, 150)       # 사용자 요청이 이미 148건 씀
    store = FakeStore(cache(n_due=5))
    loc = FakeLocator()
    out = run(store, loc, limiter=lim, place_cap=150)
    assert len(loc.calls) == 2 and out["stopped"] == "google_cap"
    assert lim.count("google:place", day) == 150
    assert lim.count(jobs.JOB_REFRESH_KEY, day) == 2     # 구글 카운터에 막힌 몫은 하루 상한에서 돌려준다


def test_refresh_stops_on_quota_error_but_keeps_results():
    store = FakeStore(cache(n_due=3, n_overdue=1))
    out = run(store, FakeLocator(fail_after=1), place_cap=150)
    updates, deletes = store.saved
    assert [u[0] for u in updates] == ["old0"]
    assert deletes == [] and out["stopped"] == "google_error"
    assert jobs.needs_attention(out)


def test_time_budget_stops_and_keeps_saved_items():
    """전체 시간 예산을 넘기면 멈추고, 이미 받은 것은 건별로 저장돼 남는다."""
    store = FakeStore(cache(n_due=5))
    out = run(store, FakeLocator(delay=0.2), place_cap=150, budget_s=0.5)
    assert out["stopped"] == "time_budget"
    assert 1 <= out["refreshed"] < 5 and len(store.updates) == out["refreshed"]


def test_no_locator_skips_refresh_but_still_deletes_overdue():
    store = FakeStore(cache(n_due=2, n_overdue=1))
    out = run(store, None, place_cap=150)
    assert store.saved == ([], ["old0"]) and out["refreshed"] == 0
    assert out["stopped"] == "no_locator"  # 설정 문제가 결과에 드러난다


# --- 엔드포인트 인증 ---

@pytest.fixture
def client():
    store = FakeStore(cache(n_due=1))
    main.app.dependency_overrides[main.get_job_deps] = lambda: (store, FakeLocator(), None)
    yield TestClient(main.app), store
    main.app.dependency_overrides.pop(main.get_job_deps, None)


def test_job_endpoint_rejects_missing_or_wrong_secret(client, monkeypatch):
    c, store = client
    monkeypatch.setenv("JOB_SECRET", "s3cret-value")
    assert c.post("/internal/jobs/daily").status_code == 401
    assert c.post("/internal/jobs/daily", headers={"X-Job-Secret": "wrong"}).status_code == 401
    assert store.woke == 0


def test_job_endpoint_closed_when_secret_unset(client, monkeypatch):
    c, store = client
    monkeypatch.delenv("JOB_SECRET", raising=False)
    assert c.post("/internal/jobs/daily", headers={"X-Job-Secret": ""}).status_code == 401
    assert store.woke == 0


def test_job_endpoint_runs_with_secret(client, monkeypatch):
    c, store = client
    monkeypatch.setenv("JOB_SECRET", "s3cret-value")
    r = c.post("/internal/jobs/daily", headers={"X-Job-Secret": "s3cret-value"})
    assert r.status_code == 200 and r.json()["refreshed"] == 1 and store.woke == 1


SA = "scheduler-invoker@proj.iam.gserviceaccount.com"
AUD = "https://api.example.run.app/internal/jobs/daily"


@pytest.fixture
def oidc(client, monkeypatch):
    """Cloud Scheduler OIDC: 구글 서명 검증은 가짜로 바꾸고, 받은 토큰·audience를 기록한다."""
    monkeypatch.setenv("JOB_SECRET", "s3cret-value")
    monkeypatch.setenv("JOB_OIDC_AUDIENCE", AUD)
    monkeypatch.setenv("JOB_INVOKER_EMAIL", SA)
    seen = []

    def fake_verify(token, audience):
        seen.append((token, audience))
        if token == "good":
            return {"email": SA, "email_verified": True}
        if token == "other-sa":
            return {"email": "someone@proj.iam.gserviceaccount.com", "email_verified": True}
        if token == "unverified":
            return {"email": SA, "email_verified": False}
        raise ValueError("bad signature")

    monkeypatch.setattr(main, "_verify_id_token", fake_verify)
    return client, seen


def test_job_endpoint_runs_with_scheduler_oidc_token(oidc):
    (c, store), seen = oidc
    r = c.post("/internal/jobs/daily", headers={"Authorization": "Bearer good"})
    assert r.status_code == 200 and store.woke == 1
    assert seen == [("good", AUD)]  # audience를 반드시 넘겨 검증


@pytest.mark.parametrize("token", ["bad", "other-sa", "unverified"])
def test_job_endpoint_rejects_invalid_or_foreign_oidc_token(oidc, token):
    (c, store), _ = oidc
    assert c.post("/internal/jobs/daily", headers={"Authorization": f"Bearer {token}"}).status_code == 401
    assert store.woke == 0


def test_job_endpoint_oidc_disabled_without_config(client, monkeypatch):
    c, store = client
    monkeypatch.setenv("JOB_SECRET", "s3cret-value")
    monkeypatch.delenv("JOB_OIDC_AUDIENCE", raising=False)
    monkeypatch.delenv("JOB_INVOKER_EMAIL", raising=False)
    monkeypatch.setattr(main, "_verify_id_token", lambda t, a: {"email": SA, "email_verified": True})
    assert c.post("/internal/jobs/daily", headers={"Authorization": "Bearer good"}).status_code == 401
    assert store.woke == 0


def test_job_endpoint_needs_database(monkeypatch):
    monkeypatch.setenv("JOB_SECRET", "s3cret-value")
    main.get_job_deps.cache_clear()
    monkeypatch.delenv("DATABASE_URL", raising=False)
    r = TestClient(main.app).post("/internal/jobs/daily", headers={"X-Job-Secret": "s3cret-value"})
    assert r.status_code == 503
    main.get_job_deps.cache_clear()


def test_expire_script_shares_job_targets():
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
    import expire_cache
    assert expire_cache.refresh_targets is jobs.refresh_targets


def test_job_endpoint_reports_missing_cache_as_502(monkeypatch):
    store = FakeStore(cache(n_due=0, n_overdue=3))
    main.app.dependency_overrides[main.get_job_deps] = lambda: (store, None, None)  # 재조회 못 함 → overdue 삭제
    monkeypatch.setenv("JOB_SECRET", "s3cret-value")
    try:
        r = TestClient(main.app).post("/internal/jobs/daily", headers={"X-Job-Secret": "s3cret-value"})
        assert r.status_code == 502 and r.json()["overdue_dropped"] == 3
    finally:
        main.app.dependency_overrides.pop(main.get_job_deps, None)


def test_job_endpoint_reports_google_error_as_502(monkeypatch):
    store = FakeStore(cache(n_due=2))
    main.app.dependency_overrides[main.get_job_deps] = lambda: (store, FakeLocator(fail_after=1), None)
    monkeypatch.setenv("JOB_SECRET", "s3cret-value")
    try:
        r = TestClient(main.app).post("/internal/jobs/daily", headers={"X-Job-Secret": "s3cret-value"})
        assert r.status_code == 502 and r.json()["stopped"] == "google_error"  # 스케줄러가 실패로 본다
        assert store.saved is not None  # 받은 것 저장·삭제는 끝냈다
    finally:
        main.app.dependency_overrides.pop(main.get_job_deps, None)


def test_job_secret_is_stripped_like_guard(client, monkeypatch):
    c, store = client
    monkeypatch.setenv("JOB_SECRET", "s3cret-value\n")  # 파일로 만든 비밀 끝 줄바꿈
    assert c.post("/internal/jobs/daily", headers={"X-Job-Secret": "s3cret-value"}).status_code == 200


# --- OIDC 공개키 캐시(1차 독립 검토 낮음: 요청마다 구글 공개키를 받아 오던 문제) ---

class _Resp:
    def __init__(self, status=200, headers=None):
        self.status, self.headers, self.data = status, headers or {}, b"{}"


def test_certs_request_is_cached_until_ttl():
    calls = []
    now = [1000.0]

    def inner(url, method="GET", **kw):
        calls.append((url, method))
        return _Resp(headers={"Cache-Control": "public, max-age=600"})

    req = main._CachedGetRequest(inner, clock=lambda: now[0])
    req("https://certs")
    req("https://certs")
    assert len(calls) == 1                  # 두 번째는 캐시
    now[0] += 601
    req("https://certs")
    assert len(calls) == 2                  # max-age가 지나면 다시 받는다


def test_certs_request_does_not_cache_failures_or_posts():
    calls = []

    def inner(url, method="GET", **kw):
        calls.append(method)
        return _Resp(status=500)

    req = main._CachedGetRequest(inner)
    req("https://certs")
    req("https://certs")
    req("https://x", method="POST")
    assert calls == ["GET", "GET", "POST"]


def test_malformed_token_is_rejected_without_fetching_keys(monkeypatch):
    fetched = []
    monkeypatch.setattr(main, "_certs_request", lambda: fetched.append(1))
    for junk in ["x", "a.b", "a..c", "a.b.c" + "x" * 5000]:
        with pytest.raises(ValueError):
            main._verify_id_token(junk, AUD)
    assert fetched == []


def test_missing_sql_matches_recommendation_filter():
    sql = " ".join(jobs.MISSING_SQL.split())
    assert "p.active" in sql and "p.theme IS NOT NULL" in sql and "p.geom IS NULL" in sql
    assert "JOIN city ci ON ci.code = p.city" in sql and "ORDER BY ci.active DESC" in sql  # D-085 서비스 중 도시 먼저
    assert "ci.active" in " ".join(jobs.JOB_CACHE_SQL.split())


def test_active_city_first_then_inactive_city_with_leftover_quota():
    """D-085 A안: 서비스 중인 도시(캐시 없음 → 만료 임박)를 먼저, 안 켠 도시는 남은 몫으로 같은 순서.
    안 켠 도시 행이 더 오래돼도 뒤로 가고, 몫이 남으면 계속 재조회해 켤 때 밀리지 않는다."""
    rows = [{"google_place_id": "off_due", "fetched_at": days_ago(29), "live": False},
            {"google_place_id": "live_due", "fetched_at": days_ago(21)}]
    missing = [{"google_place_id": "off_gone", "live": False}, "live_gone"]
    loc = FakeLocator()
    out = run(FakeStore(rows, missing), loc, place_cap=150, limit=2)
    assert loc.calls == ["live_gone", "live_due"]              # 몫이 모자라면 서비스 중 도시만
    assert out["missing_left"] == 0 and not jobs.needs_attention(out)  # 안 켠 도시가 남은 건 실패가 아님
    loc = FakeLocator()
    out = run(FakeStore(rows, missing), loc, place_cap=150, limit=20)
    assert loc.calls == ["live_gone", "live_due", "off_gone", "off_due"]  # 남은 몫으로 안 켠 도시도 계속 받음
    assert out["refreshed"] == 4 and not jobs.needs_attention(out)


def test_inactive_city_overdue_dropped_is_not_failure_but_active_is():
    rows = [{"google_place_id": "off_old", "fetched_at": days_ago(32), "live": False},
            {"google_place_id": "live_old", "fetched_at": days_ago(31)}]
    store, loc = FakeStore(rows), FakeLocator()
    out = run(store, loc, place_cap=150, limit=1)
    assert loc.calls == ["live_old"] and store.deletes == ["off_old"]   # 30일 넘게 두지 않음(약관)
    assert out["overdue_dropped"] == 0 and not jobs.needs_attention(out)
    store = FakeStore([{"google_place_id": "live_old", "fetched_at": days_ago(31)}])
    out = run(store, FakeLocator(), place_cap=150, limit=0)
    assert out["overdue_dropped"] == 1 and jobs.needs_attention(out)


def test_overdue_cache_of_unused_place_does_not_fail_job():
    """비활성·병합된 장소의 캐시(추천에 안 쓰임)는 못 받아 지워도 실패로 보지 않고, 재조회도 쓰는 장소 뒤로."""
    rows = [{"google_place_id": "unused_old", "fetched_at": days_ago(32), "used": False},
            {"google_place_id": "used_old", "fetched_at": days_ago(31)}]
    store = FakeStore(rows)
    loc = FakeLocator()
    out = run(store, loc, place_cap=150, limit=1)
    assert loc.calls == ["used_old"]
    assert store.deletes == ["unused_old"] and out["overdue_dropped"] == 0
    assert not jobs.needs_attention(out)


def test_google_404_for_missing_place_is_named_in_result():
    store = FakeStore(cache(n_due=0), missing=["closed_shop"])
    out = run(store, FakeLocator(gone={"closed_shop"}), place_cap=150)
    assert out["gone"] == ["closed_shop"] and out["missing_left"] == 1  # 사람이 장소를 비활성으로 바꿔야 함


# ---------- rec_log 보존 30일(L3b, D-057) ----------

def test_rec_log_older_than_30_days_is_deleted_exactly_30_kept():
    """경계: 만든 지 정확히 30일은 남기고, 30일을 1초라도 넘으면 지운다."""
    store = FakeStore(cache(n_due=0))
    store.rec_logs = [days_ago(1), days_ago(29), days_ago(30), days_ago(30) - timedelta(seconds=1), days_ago(45)]
    out = run(store, FakeLocator(), place_cap=150)
    assert store.rec_purged_before == NOW - timedelta(days=30)
    assert out["rec_log_purged"] == 2
    assert store.rec_logs == [days_ago(1), days_ago(29), days_ago(30)]
    assert not jobs.needs_attention(out)  # 지운 건수는 정상 작업(실패로 보지 않음)


def test_rec_log_purge_sql_is_strict_and_covers_test_rows():
    assert jobs.REC_LOG_KEEP_DAYS == 30
    sql = " ".join(jobs.PURGE_REC_LOG_SQL.split())
    assert sql == "DELETE FROM rec_log WHERE created_at < %s"  # 정확히 30일은 남김, is_test 행도 같은 기간


def test_rec_log_keep_covers_replace_and_ops_window():
    """바꾸기(R2b)는 24시간 안 rec_log를 읽고, R4 운영 지표는 기본 7일을 읽는다 → 보존 기간이 둘보다 길어야 한다."""
    from app import repo

    keep = timedelta(days=jobs.REC_LOG_KEEP_DAYS)
    assert keep > repo.REC_REPLACE_TTL
    assert keep >= timedelta(days=7)


def test_unused_cache_is_not_refreshed_even_with_spare_quota():
    """추천에 안 쓰는 캐시(비활성·병합 장소)는 몫이 남아도 재조회하지 않는다 — 구글 호출만 쓰고 기여가 없다."""
    rows = [{"google_place_id": "unused_due", "fetched_at": days_ago(28), "used": False},
            {"google_place_id": "unused_old", "fetched_at": days_ago(31), "used": False},
            {"google_place_id": "used_due", "fetched_at": days_ago(28), "used": True}]
    store = FakeStore(rows)
    loc = FakeLocator()
    out = run(store, loc, place_cap=150, limit=20)
    assert loc.calls == ["used_due"]
    assert store.deletes == ["unused_old"]                # 30일이 지나면 재조회 없이 지운다
    assert out["overdue_dropped"] == 0 and not jobs.needs_attention(out)


# ---------- D-068: 폐업 신고 장소만 매일 작업이 영업 상태를 확인 ----------

class StatusStore(FakeStore):
    """신고 대상(report_targets)과 확인 기록(save_check)을 가진 가짜 저장소. 순서 확인용으로 호출을 기록한다."""

    def __init__(self, targets, cache_rows=()):
        super().__init__(list(cache_rows))
        self.targets, self.checks, self.calls = list(targets), [], []

    def report_targets(self):
        self.calls.append("report_targets")
        return list(self.targets)

    def save_check(self, place_id, outcome, active):
        self.checks.append((place_id, outcome, active))

    def purge_rec_log(self, before):
        self.calls.append("purge_rec_log")
        return super().purge_rec_log(before)


class FakeChecker:
    def __init__(self, statuses=None, fail_after=None):
        self.statuses, self.fail_after, self.calls = statuses or {}, fail_after, []

    async def check(self, gid):
        self.calls.append(gid)
        if self.fail_after is not None and len(self.calls) > self.fail_after:
            raise RuntimeError("quota")
        return self.statuses.get(gid, "OPERATIONAL")


def target(pid, gid, recheck=False, rec_at=None):
    return {"place_id": pid, "google_place_id": gid, "recheck": recheck, "rec_at": rec_at}


def test_reported_places_are_checked_and_recorded_without_google_values():
    store = StatusStore([target("pl_a", "ga"), target("pl_b", "gb"), target("pl_c", "gc"), target("pl_d", "gd"),
                         target("pl_e", None)])
    checker = FakeChecker({"gb": "CLOSED_PERMANENTLY", "gc": "CLOSED_TEMPORARILY", "gd": "NOT_FOUND"})
    lim = guard.MemoryLimiter()
    out = run(store, None, lim, place_cap=150, checker=checker)
    assert checker.calls == ["ga", "gb", "gc", "gd"]          # google_place_id 없는 곳은 부르지 않는다
    assert store.checks == [("pl_a", "kept", None), ("pl_b", "deactivated", False), ("pl_c", "hidden_temp", False),
                            ("pl_d", "gone", None), ("pl_e", "no_google_id", None)]
    assert out["status_checked"] == 4
    assert out["status_changed"] == [{"place_id": "pl_b", "outcome": "deactivated"},
                                     {"place_id": "pl_c", "outcome": "hidden_temp"}]
    assert out["status_review"] == ["pl_d", "pl_e"]           # 사람이 판단할 곳
    day = guard.la_day_start(NOW)
    assert lim.count("google:place", day) == 4 and lim.count(jobs.JOB_STATUS_KEY, day) == 4


def test_temporarily_closed_place_is_reactivated_when_open_again():
    store = StatusStore([target("pl_t", "gt", recheck=True), target("pl_u", "gu", recheck=True)])
    out = run(store, None, place_cap=150, checker=FakeChecker({"gu": "CLOSED_TEMPORARILY"}))
    assert store.checks == [("pl_t", "kept", True), ("pl_u", "hidden_temp", False)]
    assert out["status_changed"] == [{"place_id": "pl_t", "outcome": "reactivated"}]


def test_status_checks_respect_daily_limit_and_google_counter():
    store = StatusStore([target(f"pl_{i}", f"g{i}") for i in range(5)])
    lim = guard.MemoryLimiter()
    day = guard.la_day_start(NOW)
    assert lim.take("google:place", day, 148, 150)
    out = run(store, None, lim, place_cap=150, checker=FakeChecker(), status_limit=3)
    assert len(store.checks) == 2 and out["status_stopped"] == "google_cap"
    assert lim.count(jobs.JOB_STATUS_KEY, day) == 2        # 못 쓴 몫은 돌려준다
    store2 = StatusStore([target(f"pl_{i}", f"g{i}") for i in range(5)])
    out2 = run(store2, None, place_cap=150, checker=FakeChecker(), status_limit=3)
    assert len(store2.checks) == 3 and out2["status_stopped"] == "job_limit"


def test_status_error_stops_checks_and_fails_job():
    store = StatusStore([target("pl_a", "ga"), target("pl_b", "gb")])
    out = run(store, None, place_cap=150, checker=FakeChecker(fail_after=1))
    assert store.checks == [("pl_a", "kept", None)]          # 받은 것은 남긴다
    assert out["status_stopped"] == "google_error" and jobs.needs_attention(out)


def test_status_checks_run_before_rec_log_purge():
    """신고(feedback)는 rec_log를 지우면 같이 지워진다(ON DELETE CASCADE) → 확인 대상을 먼저 읽는다."""
    store = StatusStore([target("pl_a", "ga")])
    run(store, None, place_cap=150, checker=FakeChecker())
    assert store.calls == ["report_targets", "purge_rec_log"]


def test_status_checks_run_before_location_refresh_time_budget():
    """위치 재조회가 시간 예산을 다 써도 신고 확인은 먼저 끝난다."""
    store = StatusStore([target("pl_a", "ga")], cache_rows=cache(n_due=3, n_fresh=0))
    out = run(store, FakeLocator(delay=0.2), place_cap=150, budget_s=0.1, checker=FakeChecker())
    assert store.checks == [("pl_a", "kept", None)] and out["stopped"] == "time_budget"


def test_no_checker_skips_status_step():
    store = StatusStore([target("pl_a", "ga")])
    out = run(store, None, place_cap=150)
    assert store.checks == [] and "report_targets" not in store.calls
    assert out["status_checked"] == 0 and out["status_stopped"] == "no_checker"


def test_report_targets_sql_dedupes_within_30_days_and_rechecks_temp():
    """같은 장소는 확인 뒤 30일 안 신고로 다시 부르지 않는다. 임시 휴업은 30일 뒤 다시 본다(SQL 문구 고정)."""
    sql = " ".join(jobs.REPORT_TARGETS_SQL.split())
    mark = " ".join(jobs.MARK_REPORTED_SQL.split())
    assert "f.reason = 'closed'" in mark and "f.created_at > c.checked_at" in mark and "reported_again = true" in mark
    assert "c.reported_again AND c.checked_at < now() - interval '30 days'" in sql
    assert "reported_again = false" in jobs.SAVE_CHECK_SQL
    assert "c.outcome = 'hidden_temp'" in sql
    assert jobs.CHECK_AGAIN_DAYS == 30


def test_job_endpoint_passes_status_checker_to_daily_job(monkeypatch):
    store = StatusStore([target("pl_a", "ga")])
    checker = FakeChecker({"ga": "CLOSED_PERMANENTLY"})
    main.app.dependency_overrides[main.get_job_deps] = lambda: (store, None, checker)
    monkeypatch.setenv("JOB_SECRET", "s3cret-value")
    try:
        r = TestClient(main.app).post("/internal/jobs/daily", headers={"X-Job-Secret": "s3cret-value"})
    finally:
        main.app.dependency_overrides.pop(main.get_job_deps, None)
    assert r.status_code == 200 and checker.calls == ["ga"]
    assert r.json()["status_changed"] == [{"place_id": "pl_a", "outcome": "deactivated"}]


def test_google_status_maps_404_to_not_found_and_raises_other_errors():
    from app.status import GooglePlaceStatus

    class Client:
        def __init__(self, code):
            self.code = code

        async def get(self, url, headers):
            assert headers["X-Goog-FieldMask"] == "businessStatus"
            code = self.code

            class R:
                status_code = code

                def raise_for_status(self):
                    if code >= 400:
                        raise RuntimeError(code)

                def json(self):
                    return {"businessStatus": "OPERATIONAL"}
            return R()

    assert asyncio.run(GooglePlaceStatus("k", client=Client(404)).check("g")) == "NOT_FOUND"
    assert asyncio.run(GooglePlaceStatus("k", client=Client(200)).check("g")) == "OPERATIONAL"
    with pytest.raises(RuntimeError):
        asyncio.run(GooglePlaceStatus("k", client=Client(500)).check("g"))


def test_unknown_or_blank_status_on_recheck_keeps_state_and_asks_human():
    """OPERATIONAL만 되살린다. 숨긴 장소의 값 없음·모르는 값은 그대로(hidden_temp 유지 → 30일 뒤 재확인)이고 사람이 본다."""
    store = StatusStore([target("pl_blank", "gb", recheck=True), target("pl_odd", "go"), target("pl_park", "gp")])
    out = run(store, None, place_cap=150, checker=FakeChecker({"gb": "", "go": "FUTURE_OPENING", "gp": ""}))
    assert store.checks == [("pl_blank", "hidden_temp", None), ("pl_odd", "kept", None), ("pl_park", "kept", None)]
    assert out["status_changed"] == []
    assert out["status_review"] == ["pl_blank", "pl_odd"]    # 값 없는 관광지(처음 확인)는 영업 중으로 본다


def test_status_error_names_the_place():
    store = StatusStore([target("pl_a", "ga"), target("pl_bad", "gx")])
    out = run(store, None, place_cap=150, checker=FakeChecker(fail_after=1))
    assert out["status_error_place"] == "pl_bad"


def test_job_endpoint_logs_review_list_even_on_200(caplog, monkeypatch):
    store = StatusStore([target("pl_gone", "gd")])
    main.app.dependency_overrides[main.get_job_deps] = lambda: (store, None, FakeChecker({"gd": "NOT_FOUND"}))
    monkeypatch.setenv("JOB_SECRET", "s3cret-value")
    try:
        r = TestClient(main.app).post("/internal/jobs/daily", headers={"X-Job-Secret": "s3cret-value"})
    finally:
        main.app.dependency_overrides.pop(main.get_job_deps, None)
    assert r.status_code == 200
    assert any("daily_job_review" in m.getMessage() and "pl_gone" in m.getMessage() for m in caplog.records)


def test_unchecked_report_that_purge_deletes_today_is_counted_lost_and_fails_job():
    """확인 못 한 첫 신고 중 오늘 rec_log 정리로 지워질 것(추천 기록이 30일 넘음)은 status_lost로 세고 502."""
    old = NOW - timedelta(days=jobs.REC_LOG_KEEP_DAYS, hours=1)
    store = StatusStore([target("pl_a", "ga", rec_at=NOW - timedelta(days=2)), target("pl_old", "go", rec_at=old),
                         target("pl_new", "gn", rec_at=NOW - timedelta(days=3)), target("pl_t", "gt", recheck=True)])
    out = run(store, None, place_cap=150, checker=FakeChecker(), status_limit=1)
    assert store.checks == [("pl_a", "kept", None)] and out["status_stopped"] == "job_limit"
    assert out["status_lost"] == ["pl_old"]                 # pl_old만(pl_new는 내일 다시, 재확인은 신고와 무관)
    assert jobs.needs_attention(out)


def test_nothing_lost_when_all_checked():
    store = StatusStore([target("pl_a", "ga", rec_at=NOW - timedelta(days=31))])
    out = run(store, None, place_cap=150, checker=FakeChecker())
    assert out["status_lost"] == [] and not jobs.needs_attention(out)


def test_status_step_has_its_own_time_share(monkeypatch):
    """영업 확인은 시간 몫(JOB_STATUS_BUDGET_S)만 쓰고 나머지는 위치 재조회에 남긴다."""
    monkeypatch.setattr(jobs, "JOB_STATUS_BUDGET_S", 0)
    store = StatusStore([target("pl_a", "ga")], cache_rows=cache(n_due=1, n_fresh=0))
    out = run(store, FakeLocator(), place_cap=150, checker=FakeChecker())
    assert out["status_stopped"] == "time_budget" and store.checks == []
    assert out["refreshed"] == 1                            # 재조회는 전체 예산으로 돈다


def test_recheck_only_for_hidden_places():
    sql = " ".join(jobs.REPORT_TARGETS_SQL.split())
    assert "COALESCE(c.outcome = 'hidden_temp' AND NOT p.active, false) AS recheck" in sql
