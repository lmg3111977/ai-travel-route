"""S5 남용·비용 방어 시험: IP 키, 원자적 카운터, 자정 경계, 스트림 전 429·403, Turnstile 설정. 네트워크·DB 없음."""
import contextlib
import threading
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app import guard, llm, main, pipeline, routing
from app.repo import FIXTURE_PATH, FixtureRepository
from app.status import FakeStatusChecker
from tests.test_routes import BODY

UTC = timezone.utc


# --- IP 키: X-Forwarded-For 오른쪽 값, IPv6 /64 ---

def test_client_ip_takes_rightmost_forwarded_value():
    # 앞쪽 값은 사용자가 마음대로 넣을 수 있다. Cloud Run 앞단이 붙인 맨 오른쪽 값만 믿는다.
    assert guard.client_ip("1.2.3.4, 9.9.9.9", "10.0.0.1") == "9.9.9.9"
    assert guard.client_ip(" 203.0.113.7 ", "10.0.0.1") == "203.0.113.7"
    assert guard.client_ip(None, "10.0.0.1") == "10.0.0.1"
    assert guard.client_ip("", None) == "unknown"
    assert guard.client_ip("garbage, not-an-ip", "10.0.0.1") == "10.0.0.1"


def test_ip_key_is_hashed_and_ipv6_cut_to_64():
    k = guard.ip_key("203.0.113.7")
    assert k.startswith("ip:") and "203.0.113.7" not in k and len(k) == 3 + 16
    assert guard.ip_key("203.0.113.7") == k and guard.ip_key("203.0.113.8") != k
    same64 = guard.ip_key("2001:db8:1:2:aaaa::1"), guard.ip_key("2001:db8:1:2:ffff:1:2:3")
    assert same64[0] == same64[1]                       # 같은 /64 = 한 사람
    assert guard.ip_key("2001:db8:1:3::1") != same64[0]  # 다른 /64
    assert guard.ip_key("unknown").startswith("ip:")


# --- 하루 경계: 서비스 상한 JST 자정, 구글 LA 자정 ---

def test_jst_day_start_boundary():
    before = datetime(2026, 12, 7, 14, 59, 59, tzinfo=UTC)  # JST 12/7 23:59:59
    after = datetime(2026, 12, 7, 15, 0, 0, tzinfo=UTC)     # JST 12/8 00:00
    assert guard.jst_day_start(before) == datetime(2026, 12, 6, 15, tzinfo=UTC)
    assert guard.jst_day_start(after) == datetime(2026, 12, 7, 15, tzinfo=UTC)


def test_la_day_start_boundary_and_daylight_saving():
    # 겨울(PST, UTC-8): LA 자정 = UTC 08:00 = 한국 17:00
    assert guard.la_day_start(datetime(2026, 12, 7, 7, 59, tzinfo=UTC)) == datetime(2026, 12, 6, 8, tzinfo=UTC)
    assert guard.la_day_start(datetime(2026, 12, 7, 8, 0, tzinfo=UTC)) == datetime(2026, 12, 7, 8, tzinfo=UTC)
    # 여름(PDT, UTC-7): LA 자정 = UTC 07:00 = 한국 16:00
    assert guard.la_day_start(datetime(2026, 7, 1, 7, 0, tzinfo=UTC)) == datetime(2026, 7, 1, 7, tzinfo=UTC)
    assert guard.la_day_start(datetime(2026, 7, 1, 6, 59, tzinfo=UTC)) == datetime(2026, 6, 30, 7, tzinfo=UTC)


def test_hour_start():
    assert guard.hour_start(datetime(2026, 12, 7, 3, 59, 12, tzinfo=UTC)) == datetime(2026, 12, 7, 3, tzinfo=UTC)


# --- 원자적 카운터 ---

def test_memory_limiter_never_overflows_under_concurrency():
    lim = guard.MemoryLimiter()
    w = datetime(2026, 12, 7, tzinfo=UTC)
    results: list[bool] = []
    start = threading.Barrier(50)

    def worker():
        start.wait()
        results.append(lim.take("global:rec", w, 1, 10))

    threads = [threading.Thread(target=worker) for _ in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(True) == 10
    assert lim.count("global:rec", w) == 10


def test_memory_limiter_amount_windows_and_give_back():
    lim = guard.MemoryLimiter()
    w1, w2 = datetime(2026, 12, 7, tzinfo=UTC), datetime(2026, 12, 8, tzinfo=UTC)
    assert lim.take("google:place", w1, 9, 10)
    assert not lim.take("google:place", w1, 9, 10)  # 9 + 9 > 10 이면 아무것도 세지 않는다
    assert lim.count("google:place", w1) == 9
    assert lim.take("google:place", w2, 9, 10)      # 새 하루
    lim.give_back("google:place", w1, 5)
    assert lim.count("google:place", w1) == 4
    lim.give_back("google:place", w1, 99)
    assert lim.count("google:place", w1) == 0       # 0 아래로 내려가지 않는다
    assert not lim.take("x", w1, 11, 10)            # 한 번에 상한보다 많이 요구하면 거절


def test_db_limiter_sql_is_single_atomic_statement():
    sql = " ".join(guard.TAKE_SQL.split())
    assert "INSERT INTO rate_limit" in sql and "ON CONFLICT (key, window_start) DO UPDATE" in sql
    assert "WHERE rate_limit.count + EXCLUDED.count <= %(cap)s" in sql and sql.endswith("RETURNING count")


# --- 스트림 열기 전 429·403 ---

class FakeTurnstile:
    def __init__(self, ok=True):
        self.ok, self.calls = ok, []

    async def verify(self, token, ip):
        self.calls.append((token, ip))
        return self.ok


def live_services(google=False):
    svc = pipeline.Services(repo=FixtureRepository(FIXTURE_PATH), llm=llm.PromptFakeLLM(),
                            model=llm.MODELS["haiku"], status=FakeStatusChecker(), llm_label="claude-haiku-5-5")
    if google:  # 가짜 응답이지만 실제 호출처럼 세게 한다(구글 카운터 시험용)
        svc.status.real_calls = True
        svc.walker = routing.FakeWalkRouter()
        svc.walker.real_calls = True
    return svc


@pytest.fixture
def setup():
    def make(svc=None, turnstile=None, **caps):
        g = guard.Guard(limiter=guard.MemoryLimiter(), turnstile=turnstile, **caps)
        main.app.dependency_overrides[main.get_services] = lambda: svc or live_services()
        main.app.dependency_overrides[main.get_guard] = lambda: g
        return TestClient(main.app), g
    yield make
    main.app.dependency_overrides.clear()


def test_ip_rate_limit_is_429_before_stream(setup):
    c, g = setup(ip_cap=2, daily_rec_cap=100)
    hdr = {"X-Forwarded-For": "6.6.6.6, 203.0.113.9"}
    assert c.post("/api/routes", json=BODY, headers=hdr).status_code == 200
    assert c.post("/api/routes", json=BODY, headers=hdr).status_code == 200
    r = c.post("/api/routes", json=BODY, headers=hdr)
    assert r.status_code == 429 and r.json() == {"type": "error", "code": "RATE_LIMITED", "hint": r.json()["hint"]}
    assert not r.headers["content-type"].startswith("text/event-stream")
    # 앞쪽 값을 바꿔도 같은 사람
    assert c.post("/api/routes", json=BODY, headers={"X-Forwarded-For": "7.7.7.7, 203.0.113.9"}).status_code == 429
    # 다른 사람은 통과
    assert c.post("/api/routes", json=BODY, headers={"X-Forwarded-For": "203.0.113.10"}).status_code == 200


def test_daily_cap_is_atomic_429(setup):
    c, g = setup(daily_rec_cap=1)
    assert c.post("/api/routes", json=BODY).status_code == 200
    r = c.post("/api/routes", json=BODY)
    assert r.status_code == 429 and r.json()["code"] == "DAILY_CAP" and r.json()["cap"] == "service"


def test_daily_cap_gives_back_runs_without_claude_call(setup):
    c, g = setup(daily_rec_cap=1)
    narrow = {**BODY, "duration": "half", "start_point": "umeda", "themes": ["cafe"], "budget": "low"}
    for _ in range(2):  # 후보 부족(Claude 안 부름)은 상한에서 돌려준다
        assert "NOT_ENOUGH_CANDIDATES" in c.post("/api/routes", json=narrow).text
    assert c.post("/api/routes", json=BODY).status_code == 200
    assert c.post("/api/routes", json=BODY).status_code == 429


def test_google_counter_exhausted_is_429_daily_cap(setup):
    svc = live_services(google=True)
    c, g = setup(svc=svc, daily_rec_cap=100, google_place_cap=guard.PLACE_PER_REQUEST)
    assert c.post("/api/routes", json=BODY).status_code == 200
    used = g.limiter.count("google:place", guard.la_day_start(datetime.now(UTC)))
    rec = svc.repo.rec_logs[-1]
    assert 0 < used == rec["google_calls"] - rec["meta"]["walk_calls"]  # 최악 값 중 안 쓴 만큼 돌려줬다
    assert g.limiter.count("google:routes", guard.la_day_start(datetime.now(UTC))) == rec["meta"]["walk_calls"]
    g.limiter.take("google:place", guard.la_day_start(datetime.now(UTC)), guard.PLACE_PER_REQUEST - used,
                   guard.PLACE_PER_REQUEST)  # 오늘 몫을 다 쓴 상태
    r = c.post("/api/routes", json=BODY)
    assert r.status_code == 429 and r.json()["code"] == "DAILY_CAP" and "지도" in r.json()["hint"]
    assert r.json()["cap"] == "google"  # 화면은 hint 문구가 아니라 이 계약 필드로 구분한다
    rec_day = guard.jst_day_start(datetime.now(UTC))
    assert g.limiter.count("global:rec", rec_day) == 1  # 구글에서 막힌 요청은 Claude 상한을 돌려준다


def test_routes_counter_exhausted_is_429(setup):
    c, g = setup(svc=live_services(google=True), daily_rec_cap=100, google_routes_cap=routing.MAX_WALK_CALLS - 1)
    r = c.post("/api/routes", json=BODY)
    assert r.status_code == 429 and r.json()["code"] == "DAILY_CAP"
    assert g.limiter.count("google:place", guard.la_day_start(datetime.now(UTC))) == 0


def test_fake_mode_skips_daily_and_google_counters(setup):
    fake = pipeline.Services(repo=FixtureRepository(FIXTURE_PATH), llm=llm.PromptFakeLLM(),
                             model=llm.MODELS["haiku"], status=FakeStatusChecker())
    c, g = setup(svc=fake, daily_rec_cap=0, google_place_cap=0)
    assert c.post("/api/routes", json=BODY).status_code == 200


def test_turnstile_failure_is_403_before_stream(setup):
    ts = FakeTurnstile(ok=False)
    c, g = setup(turnstile=ts, daily_rec_cap=1)
    r = c.post("/api/routes", json={**BODY, "turnstile_token": "bad"}, headers={"X-Forwarded-For": "203.0.113.5"})
    assert r.status_code == 403 and r.json()["code"] == "BOT_CHECK_FAILED"
    assert ts.calls == [("bad", "203.0.113.5")]
    assert g.limiter.count("global:rec", guard.jst_day_start(datetime.now(UTC))) == 0  # Claude 상한은 안 씀


def test_turnstile_missing_token_is_403_without_siteverify(setup):
    ts = FakeTurnstile(ok=True)
    c, _ = setup(turnstile=ts)
    assert c.post("/api/routes", json=BODY).json()["code"] == "BOT_CHECK_FAILED"
    assert ts.calls == []


def test_turnstile_success_streams(setup):
    c, _ = setup(turnstile=FakeTurnstile(ok=True), daily_rec_cap=5)
    r = c.post("/api/routes", json={**BODY, "turnstile_token": "tok"})
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")


# --- Turnstile 설정: 로컬은 건너뜀, Cloud Run은 시작 거부 ---

def test_turnstile_secret_required_on_cloud_run():
    with pytest.raises(RuntimeError):
        guard.turnstile_from_env({"K_SERVICE": "api"})
    assert guard.turnstile_from_env({}) is None
    assert isinstance(guard.turnstile_from_env({"TURNSTILE_SECRET": guard.TURNSTILE_TEST_PASS}),
                      guard.TurnstileVerifier)


def test_build_guard_caps_from_env():
    g = guard.build_guard({"DAILY_REC_CAP": "3", "GOOGLE_PLACE_DAILY_CAP": "1"})
    assert isinstance(g.limiter, guard.MemoryLimiter) and g.turnstile is None
    assert (g.daily_rec_cap, g.google_place_cap, g.google_routes_cap) == (3, 1, guard.DEFAULT_GOOGLE_ROUTES_CAP)
    assert isinstance(guard.build_guard({"DATABASE_URL": "postgresql://x"}).limiter, guard.DbLimiter)
    with pytest.raises(RuntimeError):  # Cloud Run에서 메모리 카운터면 인스턴스마다 0 → 상한이 풀린다
        guard.build_guard({"K_SERVICE": "api", "TURNSTILE_SECRET": "s"})


def test_build_guard_blank_caps_use_defaults():
    """빈 값(`GOOGLE_PLACE_DAILY_CAP=`)은 기본값(EMBED 설정과 같은 규칙). 숫자가 아닌 값은 그대로 시작을 막는다."""
    g = guard.build_guard({"DAILY_REC_CAP": "", "GOOGLE_PLACE_DAILY_CAP": "", "GOOGLE_ROUTES_DAILY_CAP": "",
                           "REPLACE_PLACE_DAILY_CAP": ""})
    assert (g.daily_rec_cap, g.google_place_cap, g.google_routes_cap, g.replace_place_cap) == (
        guard.DEFAULT_DAILY_REC_CAP, guard.DEFAULT_GOOGLE_PLACE_CAP, guard.DEFAULT_GOOGLE_ROUTES_CAP,
        guard.DEFAULT_REPLACE_PLACE_CAP)
    with pytest.raises(ValueError):
        guard.build_guard({"GOOGLE_PLACE_DAILY_CAP": "abc"})


def test_build_guard_replace_place_cap_default_and_env():
    assert guard.DEFAULT_REPLACE_PLACE_CAP == 60
    assert guard.build_guard({}).replace_place_cap == 60 and guard.Guard().replace_place_cap == 60
    assert guard.build_guard({"REPLACE_PLACE_DAILY_CAP": "5"}).replace_place_cap == 5


class FakeHttp:
    def __init__(self, payload=None, exc=None):
        self.payload, self.exc, self.sent = payload, exc, None

    async def post(self, url, data):
        self.sent = (url, data)
        if self.exc:
            raise self.exc

        class R:
            status_code = 200
            json = staticmethod(lambda: self.payload)

        return R()


def test_turnstile_verifier_posts_siteverify_and_fails_closed():
    import asyncio
    ok = FakeHttp({"success": True})
    v = guard.TurnstileVerifier("secret-x", client=ok)
    assert asyncio.run(v.verify("tok", "203.0.113.1")) is True
    assert ok.sent == (guard.SITEVERIFY_URL, {"secret": "secret-x", "response": "tok", "remoteip": "203.0.113.1"})
    assert asyncio.run(guard.TurnstileVerifier("s", client=FakeHttp({"success": False})).verify("t", "i")) is False
    bad_secret = FakeHttp({"success": False, "error-codes": ["invalid-input-secret"]})
    assert asyncio.run(guard.TurnstileVerifier("s", client=bad_secret).verify("t", "i")) is False
    assert asyncio.run(guard.TurnstileVerifier("s", client=FakeHttp(exc=OSError("down"))).verify("t", "i")) is False
    assert asyncio.run(v.verify("x" * 2049, "i")) is False  # 2048자 넘는 토큰은 보내지도 않는다


def test_disconnect_before_claude_gives_back_daily_cap():
    """연결이 끊겨 스트림 생성기가 닫혀도 안의 파이프라인을 끝내고, Claude를 안 불렀으면 일일 상한을 돌려준다."""
    import asyncio
    import time
    svc = live_services(google=True)
    slow_places = svc.repo.places
    svc.repo.places = lambda city: (time.sleep(0.5), slow_places(city))[1]  # Claude 단계 전에 끊기게 늦춘다
    g = guard.Guard(limiter=guard.MemoryLimiter(), daily_rec_cap=5)
    now = datetime.now(UTC)
    rec_day, google_day = guard.jst_day_start(now), guard.la_day_start(now)
    for key, day, n, cap in (("global:rec", rec_day, 1, 5), ("google:place", google_day, 9, 150),
                             ("google:routes", google_day, 7, 300)):
        assert g.limiter.take(key, day, n, cap)
    adm = main.Admission(req=main.RouteRequest(**BODY), rec_day=rec_day, google_day=google_day,
                         rec=1, place=9, routes=7)

    async def go():
        gen = main.routes(adm, svc, g)
        await gen.__anext__()  # accepted
        await gen.__anext__()  # stage filtering
        await gen.aclose()     # 사용자가 탭을 닫음(Claude 부르기 전)
    asyncio.run(go())
    assert g.limiter.count("global:rec", rec_day) == 0
    assert g.limiter.count("google:place", google_day) == 0
    assert g.limiter.count("google:routes", google_day) == 0


def test_ipv4_mapped_ipv6_uses_ipv4_key():
    assert guard.ip_key("::ffff:203.0.113.7") == guard.ip_key("203.0.113.7")
    assert guard.ip_key("::ffff:203.0.113.7") != guard.ip_key("::ffff:203.0.113.8")


def test_limiter_db_error_is_friendly_and_returns_taken(setup):
    c, g = setup(daily_rec_cap=5)
    real_take = g.limiter.take

    def flaky(key, window, n, cap):
        if key == "global:rec":
            raise OSError("db down")
        return real_take(key, window, n, cap)
    g.limiter.take = flaky
    r = c.post("/api/routes", json=BODY, headers={"X-Forwarded-For": "203.0.113.20"})
    assert r.status_code == 503 and r.json()["code"] == "INTERNAL"
    assert g.limiter.count(guard.ip_key("203.0.113.20"), guard.hour_start(datetime.now(UTC))) == 0


# --- 배포 확인용 우회(X-Job-Secret): Turnstile만 건너뛰고 나머지 상한은 그대로 ---

def test_job_secret_header_skips_only_turnstile(setup):
    ts = FakeTurnstile(ok=False)
    c, g = setup(turnstile=ts, job_secret="s3cret-value", ip_cap=1, daily_rec_cap=5)
    hdr = {"X-Job-Secret": "s3cret-value", "X-Forwarded-For": "203.0.113.30"}
    assert c.post("/api/routes", json=BODY, headers=hdr).status_code == 200
    assert ts.calls == []
    r = c.post("/api/routes", json=BODY, headers=hdr)  # IP 속도 제한은 그대로
    assert r.status_code == 429 and r.json()["code"] == "RATE_LIMITED"


def test_job_secret_bypass_keeps_daily_cap(setup):
    c, _ = setup(turnstile=FakeTurnstile(ok=False), job_secret="s3cret-value", daily_rec_cap=0)
    r = c.post("/api/routes", json=BODY, headers={"X-Job-Secret": "s3cret-value"})
    assert r.status_code == 429 and r.json()["code"] == "DAILY_CAP"


def test_wrong_or_unset_job_secret_does_not_bypass(setup):
    c, _ = setup(turnstile=FakeTurnstile(ok=False), job_secret="s3cret-value", daily_rec_cap=5)
    assert c.post("/api/routes", json=BODY, headers={"X-Job-Secret": "wrong"}).status_code == 403
    c, _ = setup(turnstile=FakeTurnstile(ok=False), daily_rec_cap=5)  # 비밀이 비면 빈 헤더로도 못 넘는다
    assert c.post("/api/routes", json=BODY, headers={"X-Job-Secret": ""}).status_code == 403


# --- IP 키는 HMAC(키 없이 되돌릴 수 없게), JOB_SECRET 필수(Cloud Run) ---

def test_ip_key_depends_on_secret_key():
    a, b = guard.ip_hash_key("one"), guard.ip_hash_key("two")
    assert guard.ip_key("203.0.113.7", a) != guard.ip_key("203.0.113.7", b)
    import hashlib
    plain = "ip:" + hashlib.sha256(b"203.0.113.7").hexdigest()[:16]
    assert guard.ip_key("203.0.113.7", a) != plain
    assert guard.ip_hash_key("") == guard.DEV_IP_HASH_KEY


def test_build_guard_derives_ip_key_and_requires_job_secret_on_cloud_run():
    g = guard.build_guard({"JOB_SECRET": "s"})
    assert g.job_secret == "s" and g.ip_hash_key == guard.ip_hash_key("s")
    assert guard.build_guard({}).ip_hash_key == guard.DEV_IP_HASH_KEY
    with pytest.raises(RuntimeError, match="JOB_SECRET"):
        guard.build_guard({"K_SERVICE": "api", "TURNSTILE_SECRET": "t", "DATABASE_URL": "postgresql://x"})


# --- DB 연결 풀(1차 독립 검토 중간: 카운터·repo·매일 작업이 프로세스당 작은 풀 하나를 같이 쓴다) ---

class _FakePool:
    made = []
    check_connection = staticmethod(lambda conn: None)

    def __init__(self, conninfo, **kw):
        self.conninfo, self.kw, self.used = conninfo, kw, 0
        _FakePool.made.append(self)

    @contextlib.contextmanager
    def connection(self):
        self.used += 1
        yield f"conn-from-{self.conninfo}"


@pytest.fixture
def fake_pool(monkeypatch):
    from app import db
    _FakePool.made = []
    monkeypatch.setattr(db, "ConnectionPool", _FakePool)
    monkeypatch.setattr(db, "_pools", {})
    return db


NOW = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
SESSION_URL = "postgresql://u:p@pooler.example.com:5432/postgres"
TXN_URL = "postgresql://u:p@pooler.example.com:6543/postgres"


def test_db_pool_is_shared_and_small(fake_pool):
    db = fake_pool
    with db.connection(SESSION_URL) as a, db.connection(SESSION_URL) as b:
        assert a == b == f"conn-from-{SESSION_URL}"
    assert len(_FakePool.made) == 1
    kw = _FakePool.made[0].kw
    assert 2 <= kw["max_size"] <= 5 and kw["min_size"] <= kw["max_size"]
    assert kw["timeout"] <= 10                        # 연결을 못 받으면 오래 매달리지 않고 실패(→ 503)
    assert kw["kwargs"]["connect_timeout"] == 5
    assert "prepare_threshold" not in kw["kwargs"]    # 세션 풀러는 prepared statement 그대로
    assert kw["configure"] is not None                # statement_timeout을 연결마다 설정


def test_db_pool_turns_off_prepare_for_transaction_pooler(fake_pool):
    with fake_pool.connection(TXN_URL):
        pass
    assert _FakePool.made[0].kw["kwargs"]["prepare_threshold"] is None


def test_db_pool_configure_sets_statement_timeout():
    from app import db

    class Conn:
        def __init__(self):
            self.sql, self.committed, self.autocommit = [], False, False

        def execute(self, sql):
            self.sql.append(sql)

        def commit(self):
            self.committed = True

    c = Conn()
    db._configure(c)
    assert any("statement_timeout" in s for s in c.sql) and c.committed


def test_services_use_shared_pool(fake_pool, monkeypatch):
    """guard 카운터·repo·매일 작업이 db.connect(새 연결)가 아니라 db.connection(풀)을 쓴다."""
    db = fake_pool
    from app import jobs, repo

    def no_direct(*a, **k):
        raise AssertionError("새 연결을 열면 안 됨")

    monkeypatch.setattr(db, "connect", no_direct)
    seen = []

    @contextlib.contextmanager
    def pooled(url=None):
        seen.append(url)
        yield _Recorder()

    monkeypatch.setattr(db, "connection", pooled)
    guard.DbLimiter(SESSION_URL).take("k", NOW, 1, 5)
    guard.DbLimiter(SESSION_URL).give_back("k", NOW, 1)
    repo.DbRepository(SESSION_URL).places("osaka")
    jobs.DbJobStore(SESSION_URL).wake()
    assert seen == [SESSION_URL] * 4


class _Recorder:
    description = []
    rowcount = 0

    def execute(self, *a, **k):
        return self

    def fetchone(self):
        return (1,)

    def fetchall(self):
        return []
