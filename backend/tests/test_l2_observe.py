"""L2 운영 감시: 구조화 로그(JSON·rec_id·Error Reporting 형식·비밀 가림), 오류 등급, 매일 작업 실패 로그, deep health."""
import asyncio
import io
import json
import logging
import time

import pytest
from fastapi.testclient import TestClient

from app import guard, llm, logs, main, pipeline
from app.repo import FIXTURE_PATH, FixtureRepository
from app.status import FakeStatusChecker
from tests.test_routes import BODY, parse_sse
from tests.test_s5_jobs import FakeLocator, FakeStore, cache

FAKE_ENV = {"K_SERVICE": "api", "K_REVISION": "api-00001", "ANTHROPIC_API_KEY": "sk-ant-FAKEKEY-123456",
            "GOOGLE_MAPS_SERVER_KEY": "AIzaFAKEGOOGLEKEY987", "TURNSTILE_SECRET": "0xFAKETURNSTILESECRET",
            "JOB_SECRET": "fake-job-secret-value", "DATABASE_URL": "postgresql://u:FakeDbPw42@db.example:5432/postgres"}
NOTE = "비밀노트-오사카성 야경 꼭"


@pytest.fixture
def json_logs():
    """루트 로거에 Cloud Run 형식 처리기를 하나 더 달고, 찍힌 줄을 JSON으로 돌려준다."""
    buf = io.StringIO()
    h = logging.StreamHandler(buf)
    h.setFormatter(logs.CloudJsonFormatter(logs.env_secrets(FAKE_ENV), "api", "api-00001"))
    plain_buf = io.StringIO()
    ph = logging.StreamHandler(plain_buf)
    ph.setFormatter(logs.PlainFormatter(logs.env_secrets(FAKE_ENV)))
    root = logging.getLogger()
    root.addHandler(h)
    root.addHandler(ph)
    level = root.level
    root.setLevel(logging.INFO)

    def lines():
        out = buf.getvalue().splitlines()
        for line in out:
            assert line.startswith("{")
        return [json.loads(line) for line in out]

    lines.raw = lambda: buf.getvalue() + plain_buf.getvalue()
    yield lines
    root.removeHandler(h)
    root.removeHandler(ph)
    root.setLevel(level)


def services(the_llm=None, **settings):
    return pipeline.Services(repo=FixtureRepository(FIXTURE_PATH), llm=the_llm or llm.PromptFakeLLM(),
                             model=llm.MODELS["haiku"], status=FakeStatusChecker(),
                             settings=pipeline.Settings(**settings))


@pytest.fixture
def use_services():
    def use(svc):
        main.app.dependency_overrides[main.get_services] = lambda: svc
        return TestClient(main.app)
    yield use
    main.app.dependency_overrides.pop(main.get_services, None)


class LeakyLLM:
    """공급자 오류 메시지에 프롬프트(note)와 키·DB 주소가 섞여 나오는 경우를 흉내 낸다."""

    async def stream(self, model, system, user):
        raise RuntimeError(f"provider echoed: {user[-200:]} key={FAKE_ENV['ANTHROPIC_API_KEY']} "
                           f"db={FAKE_ENV['DATABASE_URL']} pw=FakeDbPw42")
        yield ""  # noqa


class SlowLLM:
    async def stream(self, model, system, user):
        await asyncio.sleep(5)
        yield ""


# ---------- 형식 ----------

def test_json_line_has_severity_message_logger(json_logs):
    logging.getLogger("app.x").info("안녕 %s", 1)
    (e,) = json_logs()
    assert e["severity"] == "INFO" and e["message"] == "안녕 1" and e["logger"] == "app.x"
    assert "@type" not in e and "rec_id" not in e


def test_exception_log_is_error_reporting_format(json_logs):
    try:
        1 / 0
    except ZeroDivisionError:
        logging.getLogger("app.x").exception("터짐")
    (e,) = json_logs()
    assert e["severity"] == "ERROR"
    assert e["message"].startswith("터짐\nTraceback (most recent call last):") and "ZeroDivisionError" in e["message"]
    assert e["@type"] == logs.ERROR_EVENT_TYPE
    assert e["serviceContext"] == {"service": "api", "version": "api-00001"}
    assert e["context"]["reportLocation"]["functionName"] == "test_exception_log_is_error_reporting_format"


def test_setup_uses_json_on_cloud_run_and_plain_locally():
    root = logging.getLogger()
    try:
        logs.setup(FAKE_ENV)
        (h,) = root.handlers
        assert isinstance(h.formatter, logs.CloudJsonFormatter)
        assert logging.getLogger("uvicorn.error").handlers == [] and logging.getLogger("uvicorn.error").propagate
        assert logging.getLogger("uvicorn.access").level == logging.WARNING
        logs.setup({})
        (h,) = root.handlers
        assert isinstance(h.formatter, logs.PlainFormatter)
    finally:
        logs.setup({})


# ---------- rec_id·비밀 ----------

def test_pipeline_logs_carry_rec_id_and_hide_secrets_and_note(json_logs, use_services):
    c = use_services(services(LeakyLLM()))
    r = c.post("/api/routes", json={**BODY, "note": NOTE, "turnstile_token": "tok-FAKE-TURNSTILE"})
    events = parse_sse(r.text)
    rec_id = events[0][1]["rec_id"]
    assert events[-1][0] == "done"  # LLM 실패는 대체 결과
    failed = [e for e in json_logs() if e["message"].startswith("LLM 호출 실패")]
    assert failed and all(e["rec_id"] == rec_id for e in failed)
    raw = json_logs.raw()
    assert "provider echoed" in raw  # 메시지는 남고
    for secret in [NOTE, "tok-FAKE-TURNSTILE", "FakeDbPw42", "db.example", *logs.env_secrets(FAKE_ENV)]:
        assert secret not in raw, secret  # 비밀·note 원문은 가려진다
    assert logs.REDACTED in raw


def test_rec_id_does_not_leak_after_request(json_logs, use_services):
    c = use_services(services())
    c.post("/api/routes", json=BODY)
    logging.getLogger("app.x").warning("다음 일")
    assert "rec_id" not in json_logs()[-1]


def test_replace_logs_carry_rec_id(json_logs, use_services):
    svc = services()
    c = use_services(svc)
    events = parse_sse(c.post("/api/routes", json=BODY).text)
    rec_id = events[0][1]["rec_id"]
    pid = next(d["id"] for t, d in events if t == "place")
    svc.repo.get_rec_log = lambda _id: (_ for _ in ()).throw(RuntimeError("db down"))
    r = c.post("/api/routes/replace", json={"rec_id": rec_id, "replace_id": pid, "kept_ids": [pid]})
    assert r.status_code == 503
    (e,) = [e for e in json_logs() if e["message"].startswith("rec_log 읽기 실패")]
    assert e["severity"] == "ERROR" and e["rec_id"] == rec_id


# ---------- 오류 등급 ----------

def test_expected_refusals_are_not_error(caplog, use_services):
    c = use_services(services())
    caplog.set_level(logging.DEBUG)
    assert c.post("/api/routes", json={}).status_code == 422
    main.app.dependency_overrides[main.get_guard] = lambda: guard.Guard(limiter=guard.MemoryLimiter(), ip_cap=0)
    assert c.post("/api/routes", json=BODY).status_code == 429
    assert not [r for r in caplog.records if r.levelno >= logging.ERROR]


def test_unhandled_exception_is_error_500_with_stack(caplog, use_services):
    svc = services()
    svc.repo.cities = lambda: (_ for _ in ()).throw(RuntimeError("예상 못 한 실패"))
    r = use_services(svc).get("/api/cities")
    assert r.status_code == 500 and r.json()["code"] == "INTERNAL"
    (rec,) = [r for r in caplog.records if r.levelno >= logging.ERROR]
    assert rec.exc_info and "/api/cities" in rec.getMessage()


def test_unhandled_500_keeps_cors_header(use_services):
    svc = services()
    svc.repo.cities = lambda: (_ for _ in ()).throw(RuntimeError("x"))
    r = use_services(svc).get("/api/cities", headers={"Origin": "http://localhost:5173"})
    assert r.status_code == 500 and r.headers.get("access-control-allow-origin") == "http://localhost:5173"


def test_stream_timeout_is_error_with_rec_id(json_logs, use_services):
    c = use_services(services(SlowLLM(), deadline_s=0.2, llm_timeout_s=10))
    events = parse_sse(c.post("/api/routes", json=BODY).text)
    assert events[-1][0] == "error" and events[-1][1]["code"] == "UPSTREAM_TIMEOUT"
    (e,) = [e for e in json_logs() if e["severity"] == "ERROR"]
    assert "UPSTREAM_TIMEOUT" in e["message"] and e["rec_id"] == events[0][1]["rec_id"]


# ---------- 매일 작업 ----------

@pytest.fixture
def job_client(monkeypatch):
    monkeypatch.setenv("JOB_SECRET", "s3cret-value")

    def make(deps):
        main.app.dependency_overrides[main.get_job_deps] = lambda: deps
        return lambda: TestClient(main.app).post("/internal/jobs/daily", headers={"X-Job-Secret": "s3cret-value"})
    yield make
    main.app.dependency_overrides.pop(main.get_job_deps, None)


def failed_lines(caplog):
    return [r for r in caplog.records if "daily_job_failed" in r.getMessage()]


def test_daily_job_502_logs_one_daily_job_failed_error(caplog, job_client):
    r = job_client((FakeStore(cache(n_due=2)), FakeLocator(fail_after=1)))()
    assert r.status_code == 502
    (rec,) = failed_lines(caplog)
    assert rec.levelno == logging.ERROR


def test_daily_job_ok_logs_no_failure(caplog, job_client):
    assert job_client((FakeStore(cache(n_due=0)), None))().status_code == 200
    assert failed_lines(caplog) == []


def test_daily_job_exception_logs_daily_job_failed(caplog, job_client):
    store = FakeStore(cache(n_due=0))
    store.wake = lambda: (_ for _ in ()).throw(RuntimeError("db gone"))
    r = job_client((store, None))()
    assert r.status_code == 500
    (rec,) = failed_lines(caplog)
    assert rec.levelno == logging.ERROR and rec.exc_info


# ---------- deep health ----------

class Clock:
    t = 0.0

    def __call__(self):
        return self.t


def test_deep_health_ok_and_cached():
    calls = []
    clock = Clock()
    h = main.DbHealth(lambda: calls.append(1), clock=clock)
    main.app.dependency_overrides[main.get_db_health] = lambda: h
    try:
        c = TestClient(main.app)
        r = c.get("/api/health/deep")
        assert r.status_code == 200 and r.json() == {"ok": True}
        assert c.get("/api/health/deep").status_code == 200
        assert len(calls) == 1  # 캐시 기간 안 두 번째 호출은 DB를 안 부른다
        clock.t += main.DB_HEALTH_TTL_S + 1
        c.get("/api/health/deep")
        assert len(calls) == 2
    finally:
        main.app.dependency_overrides.pop(main.get_db_health, None)


def test_deep_health_failure_is_503_without_detail():
    def ping():
        raise RuntimeError("connection to postgresql://u:FakeDbPw42@db.example failed")
    main.app.dependency_overrides[main.get_db_health] = lambda: main.DbHealth(ping)
    try:
        r = TestClient(main.app).get("/api/health/deep")
        assert r.status_code == 503 and r.json() == {"ok": False}
    finally:
        main.app.dependency_overrides.pop(main.get_db_health, None)


def test_deep_health_timeout_is_503():
    import time as _t
    main.app.dependency_overrides[main.get_db_health] = lambda: main.DbHealth(lambda: _t.sleep(1), timeout_s=0.1)
    try:
        assert TestClient(main.app).get("/api/health/deep").status_code == 503
    finally:
        main.app.dependency_overrides.pop(main.get_db_health, None)


def test_deep_health_without_database_is_ok():
    main.app.dependency_overrides[main.get_db_health] = lambda: None
    try:
        r = TestClient(main.app).get("/api/health/deep")
        assert r.status_code == 200 and r.json() == {"ok": True, "db": "none"}
    finally:
        main.app.dependency_overrides.pop(main.get_db_health, None)


def test_deep_health_in_flight_check_does_not_take_a_thread():
    """확인 중(잠금이 잡힘)에 온 호출은 스레드를 기다리지 않고 직전 결과로 답한다."""
    calls = []
    h = main.DbHealth(lambda: calls.append(1))
    h._lock.acquire()
    try:
        assert asyncio.run(h.check()) is False and calls == []
    finally:
        h._lock.release()
    assert asyncio.run(h.check()) is True and calls == [1]


def test_deep_health_first_check_concurrent_call_waits_for_result():
    """인스턴스 첫 확인 중에 온 호출은 아직 확인하지 않은 초기값(False)이 아니라 진행 중 확인의 결과를 함께 기다린다."""
    import threading as _th
    gate, calls = _th.Event(), []

    def ping():
        calls.append(1)
        gate.wait(2)

    h = main.DbHealth(ping)

    async def run():
        first = asyncio.create_task(h.check())
        await asyncio.sleep(0.05)  # 첫 확인이 잠금을 잡고 스레드에서 도는 중
        second = asyncio.create_task(h.check())
        await asyncio.sleep(0.05)
        assert not second.done()
        gate.set()
        return await first, await second

    assert asyncio.run(run()) == (True, True) and calls == [1]


def test_deep_health_first_check_concurrent_call_times_out_false():
    import threading as _th
    gate = _th.Event()
    h = main.DbHealth(lambda: gate.wait(2), timeout_s=0.1)

    async def run():
        first = asyncio.create_task(h.check())
        await asyncio.sleep(0.02)
        try:
            a = await first
            t0 = time.monotonic()
            b = await h.check()  # 첫 확인이 아직 안 끝남: 결과 없이 바로 False가 아니라 timeout_s만큼 함께 기다린다
            return a, b, time.monotonic() - t0
        finally:
            gate.set()  # 확인 스레드를 끝내 asyncio.run이 기다리지 않게

    a, b, waited = asyncio.run(run())
    assert (a, b) == (False, False) and waited >= 0.08


def test_deep_health_releases_lock_after_timeout():
    """시간 초과로 503을 준 뒤에도 확인 스레드가 끝나면 잠금이 풀려 다음 확인이 다시 DB를 본다."""
    import time as _t
    clock = Clock()
    h = main.DbHealth(lambda: _t.sleep(0.3), timeout_s=0.05, clock=clock)
    assert asyncio.run(h.check()) is False
    _t.sleep(0.5)
    assert h._lock.acquire(blocking=False)
    h._lock.release()


def test_voyage_key_is_redacted():
    """R1부터 서버가 쓰는 VOYAGE_API_KEY도 로그에서 가린다(L5 초안 검토에서 발견)."""
    env = {**FAKE_ENV, "VOYAGE_API_KEY": "pa-FAKEVOYAGEKEY-5555"}
    assert "pa-FAKEVOYAGEKEY-5555" in logs.env_secrets(env)
