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
    def __init__(self, cache):
        self.cache = cache
        self.woke = 0
        self.saved = None
        self.purged_before = None

    def now(self):
        return NOW

    def wake(self):
        self.woke += 1
        return 124

    def null_expired_pins(self):
        return 3

    def cache_rows(self):
        return list(self.cache)

    def save_cache(self, updates, deletes):
        self.saved = (updates, deletes)

    def purge_rate_limit(self, before):
        self.purged_before = before
        return 7


class FakeLocator:
    def __init__(self, gone=(), fail_after=None):
        self.gone, self.fail_after, self.calls = set(gone), fail_after, []

    async def get_location(self, pid):
        self.calls.append(pid)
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
    assert loc.calls == ["due0", "due1", "old0"]        # 오래된 것부터가 아니라 fetched_at 순(CACHE_SQL) 그대로
    updates, deletes = store.saved
    assert [u[0] for u in updates] == ["due0", "old0"]
    assert deletes == ["due1"]                           # 구글에서 사라진 장소는 캐시 삭제
    assert store.purged_before == NOW - timedelta(days=jobs.RATE_LIMIT_KEEP_DAYS)
    assert out["rate_limit_purged"] == 7


def test_refresh_respects_job_limit_and_deletes_overdue_left_over():
    store = FakeStore(cache(n_due=0, n_overdue=5))
    loc = FakeLocator()
    out = run(store, loc, place_cap=150, limit=2)
    assert len(loc.calls) == 2
    updates, deletes = store.saved
    assert len(updates) == 2 and len(deletes) == 3       # 30일 넘었는데 못 한 것은 지운다(30일 넘게 두지 않음)
    assert out["refreshed"] == 2 and out["deleted"] == 3


def test_refresh_stops_at_google_counter_and_counts_calls():
    lim = guard.MemoryLimiter()
    day = guard.la_day_start(NOW)
    assert lim.take("google:place", day, 148, 150)       # 사용자 요청이 이미 148건 씀
    store = FakeStore(cache(n_due=5))
    loc = FakeLocator()
    out = run(store, loc, limiter=lim, place_cap=150)
    assert len(loc.calls) == 2 and out["stopped"] == "google_cap"
    assert lim.count("google:place", day) == 150


def test_refresh_stops_on_quota_error_but_keeps_results():
    store = FakeStore(cache(n_due=3, n_overdue=1))
    out = run(store, FakeLocator(fail_after=1), place_cap=150)
    updates, deletes = store.saved
    assert [u[0] for u in updates] == ["due0"]
    assert deletes == ["old0"] and out["stopped"] == "google_error"


def test_no_locator_skips_refresh_but_still_deletes_overdue():
    store = FakeStore(cache(n_due=2, n_overdue=1))
    out = run(store, None, place_cap=150)
    assert store.saved == ([], ["old0"]) and out["refreshed"] == 0
    assert out["stopped"] == "no_locator"  # 설정 문제가 결과에 드러난다


# --- 엔드포인트 인증 ---

@pytest.fixture
def client():
    store = FakeStore(cache(n_due=1))
    main.app.dependency_overrides[main.get_job_deps] = lambda: (store, FakeLocator())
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


def test_job_endpoint_reports_google_error_as_502(monkeypatch):
    store = FakeStore(cache(n_due=2))
    main.app.dependency_overrides[main.get_job_deps] = lambda: (store, FakeLocator(fail_after=0))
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
