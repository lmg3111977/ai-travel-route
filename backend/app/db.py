"""DB 연결(Supabase PostgreSQL). 주소는 환경변수 DATABASE_URL, 없으면 backend/.env의 같은 이름 한 줄만 읽는다.

세션 풀러(포트 5432)는 prepared statement를 그대로 쓴다. 트랜잭션 풀러(포트 6543)일 때만 끈다(A-14).
주소·비밀번호는 어디에도 출력하지 않는다.

- connection(url): 서버(guard 카운터·repo·매일 작업)가 같이 쓰는 프로세스당 작은 풀(A-10, 최대 POOL_MAX).
  연결을 POOL_WAIT_S 안에 못 받으면 PoolTimeout(호출한 쪽이 503 등으로 처리). 연결마다 statement_timeout을 건다
  (트랜잭션 풀러는 세션 SET이 다음 트랜잭션에 이어진다는 보장이 없다 — 지금은 세션 풀러).
- connect(url): 스크립트(backend/scripts)용 단발 연결.
"""
import os
import threading
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlparse

import psycopg
from psycopg_pool import ConnectionPool

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
TRANSACTION_POOLER_PORT = 6543
CONNECT_TIMEOUT_S = 5
STATEMENT_TIMEOUT_MS = 15000  # [제안] 한 문장 15초(요청 마감 50초·Cloud Run 120초 안)
POOL_MIN, POOL_MAX = 1, 4     # 인스턴스 2개 × 4 = 최대 8 연결(세션 풀러 한도 안)
POOL_WAIT_S = 5.0

_pools: dict[str, ConnectionPool] = {}
_pools_lock = threading.Lock()


def env_file_value(name: str, path: Path | None = None) -> str | None:
    """backend/.env(또는 path)의 같은 이름 한 줄만 읽는다(환경변수는 안 봄, BOM 허용). 값은 출력하지 않는다."""
    path = path or ENV_FILE
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() == name:
            return value.strip().strip('"').strip("'") or None
    return None


def database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip() or env_file_value("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL이 비어 있습니다(환경변수 또는 backend/.env).")
    return url


def is_transaction_pooler(url: str) -> bool:
    return urlparse(url).port == TRANSACTION_POOLER_PORT


def connect(url: str | None = None) -> psycopg.Connection:
    url = url or database_url()
    conn = psycopg.connect(url)
    if is_transaction_pooler(url):
        conn.prepare_threshold = None
    return conn


def _configure(conn) -> None:
    conn.execute(f"SET statement_timeout = {STATEMENT_TIMEOUT_MS}")
    conn.commit()  # 풀에 돌려줄 때 idle 상태여야 한다


def _pool(url: str) -> ConnectionPool:
    with _pools_lock:
        pool = _pools.get(url)
        if pool is None:
            kwargs: dict = {"connect_timeout": CONNECT_TIMEOUT_S}
            if is_transaction_pooler(url):
                kwargs["prepare_threshold"] = None
            pool = ConnectionPool(url, kwargs=kwargs, min_size=POOL_MIN, max_size=POOL_MAX, timeout=POOL_WAIT_S,
                                  configure=_configure, check=ConnectionPool.check_connection, open=True,
                                  name="app")
            _pools[url] = pool
        return pool


@contextmanager
def connection(url: str | None = None):
    """풀에서 연결을 빌려 준다. 블록이 예외 없이 끝나면 commit, 예외면 rollback 후 풀에 돌려준다."""
    with _pool(url or database_url()).connection() as conn:
        yield conn
