"""DB 연결(Supabase PostgreSQL). 주소는 환경변수 DATABASE_URL, 없으면 backend/.env의 같은 이름 한 줄만 읽는다.

세션 풀러(포트 5432)는 prepared statement를 그대로 쓴다. 트랜잭션 풀러(포트 6543)일 때만 끈다(A-14).
주소·비밀번호는 어디에도 출력하지 않는다.
"""
import os
from pathlib import Path
from urllib.parse import urlparse

import psycopg

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
TRANSACTION_POOLER_PORT = 6543


def database_url() -> str:
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url and ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() == "DATABASE_URL":
                url = value.strip().strip('"').strip("'")
                break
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
