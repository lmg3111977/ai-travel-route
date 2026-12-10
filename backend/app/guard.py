"""남용·비용 방어(S5, 5_구현계획 다각도 검토 반영): IP 속도 제한, 전역 일일 상한, 구글 호출 카운터, Turnstile.

모두 스트림을 열기 전에 검사한다(429·403, 본문은 ErrorEvent). 카운터는 rate_limit 표 한 곳에 키 이름공간으로 센다:
- `replace:ip:<HMAC>` 한 시간 창. R2b 바꾸기(Claude 안 부름)만 따로 센다.
- `feedback:ip:<HMAC>` 한 시간 창. L7 의견(별점·신고)만 따로 센다.
- `search:ip:<HMAC>` 한 시간 창. P4 장소 검색(꼭 갈 곳 고르기, 우리 DB만)만 따로 센다.
- `ip:<HMAC>`      한 시간 창. IP는 X-Forwarded-For의 맨 오른쪽 값(Cloud Run 앞단이 붙인 값), IPv6는 /64로 자른 뒤
                   HMAC-SHA256(키는 JOB_SECRET에서 파생). 키 없는 해시는 IPv4 전수 대입으로 되돌려져 IP 저장과 같다.
- `global:rec`     JST 자정 하루. 실제 Claude를 부른 서비스 요청 수(DAILY_REC_CAP). 시험(is_test)은 엔드포인트를 거치지 않는다.
- `google:place`   LA 자정 하루(구글 쿼터 초기화 시각). Place Details — 매일 작업만 쓴다(30일 위치 재조회·폐업 신고 장소
                   영업 확인 D-068). 추천·바꾸기는 D-068부터 Places를 부르지 않는다.
- `google:routes`  LA 자정 하루. Routes 도보(추천 요청당 최악 값: 단일 7·여러 날 14, 바꾸기 7).
세는 방식: 요청마다 최악 값을 먼저 잡고(take, 넘치면 아무것도 세지 않고 거절) 끝나면 안 쓴 만큼 돌려준다(give_back).
DB는 `INSERT … ON CONFLICT … DO UPDATE … WHERE … RETURNING` 한 문장이라 동시 요청에서도 넘치지 않는다.
"""
import hashlib
import hmac
import ipaddress
import logging
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Protocol
from zoneinfo import ZoneInfo

from app import routing

log = logging.getLogger(__name__)

JST = ZoneInfo("Asia/Tokyo")
LA = ZoneInfo("America/Los_Angeles")

DEFAULT_DAILY_REC_CAP = 15
DEFAULT_IP_CAP = 10                 # [제안] IP당 한 시간 10회(S4 확인 스크립트 9회가 들어가는 값)
DEFAULT_REPLACE_IP_CAP = 30         # [제안] R2b 바꾸기: IP당 한 시간 30회(키 `replace:ip:…`, 추천과 따로 셈)
DEFAULT_SEARCH_IP_CAP = 60          # [제안] P4 장소 검색: IP당 한 시간 60회(키 `search:ip:…`, 글자를 칠 때마다가 아니라 화면이 멈춘 뒤 부름)
DEFAULT_FEEDBACK_IP_CAP = 30        # [제안] L7 의견: IP당 한 시간 30회(키 `feedback:ip:…`, 추천 10회 × 표 1 + 신고 몇 건이 들어가는 값)
DEFAULT_GOOGLE_PLACE_CAP = 150      # 콘솔 일일 쿼터 GetPlace 150과 같게
DEFAULT_GOOGLE_ROUTES_CAP = 300     # 콘솔 일일 쿼터 ComputeRoutes 300과 같게
ROUTES_PER_REQUEST = routing.MAX_WALK_CALLS
MULTI_ROUTES_PER_REQUEST = routing.MULTI_MAX_WALK_CALLS  # P5 여러 날 요청이 미리 잡는 google:routes


def routes_per_request(duration: str) -> int:
    """추천 요청이 미리 잡는 google:routes 최악 값(끝나면 안 쓴 만큼 돌려준다)."""
    return MULTI_ROUTES_PER_REQUEST if duration == "multi" else ROUTES_PER_REQUEST

SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
TURNSTILE_TEST_PASS = "1x0000000000000000000000000000000AA"  # Cloudflare 공개 테스트 비밀(항상 통과)
TURNSTILE_TEST_FAIL = "2x0000000000000000000000000000000AA"  # 항상 실패
TOKEN_MAX_LEN = 2048
DEV_IP_HASH_KEY = b"local-dev-ip-hash-key"  # 로컬에서 JOB_SECRET이 빌 때만


# ---------- IP 키 ----------

def client_ip(xff: str | None, peer: str | None) -> str:
    """X-Forwarded-For의 맨 오른쪽 값. 앞쪽 값은 사용자가 꾸밀 수 있어 쓰지 않는다. 없거나 IP가 아니면 연결 주소."""
    for cand in ((xff or "").split(",")[-1].strip(), (peer or "").strip()):
        try:
            return str(ipaddress.ip_address(cand))
        except ValueError:
            continue
    return "unknown"


def ip_hash_key(job_secret: str) -> bytes:
    """IP 해시 키 = HMAC(JOB_SECRET, "ip-hash-v1"). 비면 고정 개발용 키(Cloud Run은 build_guard가 시작을 막음)."""
    if not job_secret:
        return DEV_IP_HASH_KEY
    return hmac.new(job_secret.encode(), b"ip-hash-v1", hashlib.sha256).digest()


def ip_key(ip: str, key: bytes = DEV_IP_HASH_KEY) -> str:
    try:
        addr = ipaddress.ip_address(ip)
        if addr.version == 6 and addr.ipv4_mapped:  # ::ffff:a.b.c.d는 IPv4 한 주소
            addr = addr.ipv4_mapped
        net = str(ipaddress.ip_network(f"{addr}/64", strict=False)) if addr.version == 6 else str(addr)
    except ValueError:
        net = ip
    return "ip:" + hmac.new(key, net.encode(), hashlib.sha256).hexdigest()[:16]


# ---------- 창 시작 시각 ----------

def _day_start(now: datetime, tz: ZoneInfo) -> datetime:
    local = now.astimezone(tz)
    return local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)


def jst_day_start(now: datetime) -> datetime:
    return _day_start(now, JST)


def la_day_start(now: datetime) -> datetime:
    return _day_start(now, LA)


def hour_start(now: datetime) -> datetime:
    return now.astimezone(timezone.utc).replace(minute=0, second=0, microsecond=0)


# ---------- 카운터 ----------

class Limiter(Protocol):
    def take(self, key: str, window_start: datetime, amount: int, cap: int) -> bool: ...
    def give_back(self, key: str, window_start: datetime, amount: int) -> None: ...


class MemoryLimiter:
    """DB 없는 개발 서버·시험용. 프로세스 안에서만 센다."""

    def __init__(self) -> None:
        self._counts: dict[tuple[str, datetime], int] = {}
        self._lock = threading.Lock()

    def take(self, key, window_start, amount, cap) -> bool:
        with self._lock:
            n = self._counts.get((key, window_start), 0) + amount
            if n > cap:
                return False
            self._counts[(key, window_start)] = n
            return True

    def give_back(self, key, window_start, amount) -> None:
        with self._lock:
            k = (key, window_start)
            self._counts[k] = max(self._counts.get(k, 0) - amount, 0)

    def count(self, key, window_start) -> int:
        return self._counts.get((key, window_start), 0)


TAKE_SQL = """
INSERT INTO rate_limit (key, window_start, count) VALUES (%(key)s, %(window)s, %(n)s)
ON CONFLICT (key, window_start) DO UPDATE SET count = rate_limit.count + EXCLUDED.count
WHERE rate_limit.count + EXCLUDED.count <= %(cap)s
RETURNING count
"""
GIVE_BACK_SQL = """
UPDATE rate_limit SET count = GREATEST(count - %(n)s, 0) WHERE key = %(key)s AND window_start = %(window)s
"""


class DbLimiter:
    def __init__(self, url: str | None = None) -> None:
        self._url = url

    def take(self, key, window_start, amount, cap) -> bool:
        if amount > cap:
            return False
        from app import db
        with db.connection(self._url) as conn:
            row = conn.execute(TAKE_SQL, {"key": key, "window": window_start, "n": amount, "cap": cap}).fetchone()
        return row is not None

    def give_back(self, key, window_start, amount) -> None:
        from app import db
        with db.connection(self._url) as conn:
            conn.execute(GIVE_BACK_SQL, {"key": key, "window": window_start, "n": amount})


# ---------- Turnstile ----------

class TurnstileVerifier:
    """siteverify로 토큰 확인. 네트워크 오류·이상한 응답은 실패로 본다(닫힌 쪽으로)."""

    def __init__(self, secret: str, client=None, timeout_s: float = 5.0) -> None:
        self._secret = secret
        if client is None:
            import httpx2
            client = httpx2.AsyncClient(timeout=timeout_s)
        self._client = client

    async def verify(self, token: str, ip: str) -> bool:
        if not token or len(token) > TOKEN_MAX_LEN:
            return False
        try:
            r = await self._client.post(SITEVERIFY_URL, data={"secret": self._secret, "response": token,
                                                              "remoteip": ip})
            body = r.json() if r.status_code == 200 else {}
            if body.get("success") is True:
                return True
            codes = body.get("error-codes") or [f"http {r.status_code}"]
            # 비밀 값이 틀리면 모든 사용자가 403 → 봇과 구분되게 error로 남긴다
            level = logging.ERROR if {"invalid-input-secret", "missing-input-secret"} & set(codes) else logging.INFO
            log.log(level, "Turnstile 거절 %s", codes)
            return False
        except Exception:
            log.warning("Turnstile siteverify 실패", exc_info=True)
            return False


def turnstile_from_env(env) -> TurnstileVerifier | None:
    """TURNSTILE_SECRET이 비면 로컬은 검사를 건너뛰고(None), Cloud Run(K_SERVICE 있음)은 시작을 막는다."""
    secret = env.get("TURNSTILE_SECRET", "").strip()
    if not secret:
        if env.get("K_SERVICE"):
            raise RuntimeError("TURNSTILE_SECRET must be set on Cloud Run")
        return None
    return TurnstileVerifier(secret)


# ---------- 묶음 ----------

@dataclass
class Guard:
    limiter: Limiter = field(default_factory=MemoryLimiter)
    turnstile: TurnstileVerifier | None = None
    daily_rec_cap: int = DEFAULT_DAILY_REC_CAP
    ip_cap: int = DEFAULT_IP_CAP
    replace_ip_cap: int = DEFAULT_REPLACE_IP_CAP
    feedback_ip_cap: int = DEFAULT_FEEDBACK_IP_CAP
    search_ip_cap: int = DEFAULT_SEARCH_IP_CAP
    google_place_cap: int = DEFAULT_GOOGLE_PLACE_CAP
    google_routes_cap: int = DEFAULT_GOOGLE_ROUTES_CAP
    job_secret: str = ""  # 같으면 Turnstile만 건너뜀(배포 확인 스크립트). 비면 우회 없음
    ip_hash_key: bytes = DEV_IP_HASH_KEY

    def is_job_caller(self, header: str | None) -> bool:
        return bool(self.job_secret) and hmac.compare_digest((header or "").encode(), self.job_secret.encode())


def _int_env(env, name: str, default: int) -> int:
    """빈 값(공백만 포함)은 기본값(EMBED 설정과 같은 규칙). 숫자가 아니면 ValueError로 시작을 막는다."""
    raw = (env.get(name) or "").strip()
    return int(raw) if raw else default


def build_guard(env) -> Guard:
    """DATABASE_URL이 있으면 DB 카운터(rate_limit), 없으면 메모리. 상한은 환경변수로 낮춰 배포 후 초과를 확인할 수 있다.
    Cloud Run에서 DATABASE_URL이 비면 시작을 막는다(메모리 카운터는 인스턴스마다·재시작마다 0이라 상한이 풀린다).
    JOB_SECRET도 Cloud Run에서는 필수다(IP 해시 키·매일 작업·배포 확인 우회)."""
    if env.get("K_SERVICE") and not env.get("DATABASE_URL"):
        raise RuntimeError("DATABASE_URL must be set on Cloud Run (rate_limit counters)")
    job_secret = env.get("JOB_SECRET", "").strip()
    if env.get("K_SERVICE") and not job_secret:
        raise RuntimeError("JOB_SECRET must be set on Cloud Run")
    return Guard(
        limiter=DbLimiter(env["DATABASE_URL"]) if env.get("DATABASE_URL") else MemoryLimiter(),
        turnstile=turnstile_from_env(env),
        daily_rec_cap=_int_env(env, "DAILY_REC_CAP", DEFAULT_DAILY_REC_CAP),
        google_place_cap=_int_env(env, "GOOGLE_PLACE_DAILY_CAP", DEFAULT_GOOGLE_PLACE_CAP),
        google_routes_cap=_int_env(env, "GOOGLE_ROUTES_DAILY_CAP", DEFAULT_GOOGLE_ROUTES_CAP),
        job_secret=job_secret,
        ip_hash_key=ip_hash_key(job_secret),
    )
