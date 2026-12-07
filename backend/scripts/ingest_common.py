"""S2a 적재 스크립트 공통: 오사카 bbox, 이름 정규화, 장소 ID, DB 실행."""
import hashlib
import math
import re
import sys
import unicodedata
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

CITY = "osaka"
# S0 집계(내 지도 오사카 48곳)를 다시 만드는 범위. migrations/0001_baseline.sql의 city 시드와 같아야 한다(시험이 검사).
OSAKA_BBOX = {"min_lat": 34.55, "max_lat": 34.78, "min_lng": 135.35, "max_lng": 135.62}
# 출발 지점(migrations/0001_baseline.sql city 시드와 같아야 한다, 시험이 검사).
START_POINTS = {"namba": {"lat": 34.6664, "lng": 135.5010}, "umeda": {"lat": 34.7025, "lng": 135.4959}}

_JA = re.compile(r"[぀-ヿ一-鿿]")


def in_bbox(lat, lng, bbox=OSAKA_BBOX) -> bool:
    if lat is None or lng is None:
        return False
    return bbox["min_lat"] <= lat <= bbox["max_lat"] and bbox["min_lng"] <= lng <= bbox["max_lng"]


def distance_m(lat1, lng1, lat2, lng2) -> float:
    """두 점 사이 직선(대원) 거리, 미터."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    h = (math.sin((p2 - p1) / 2) ** 2
         + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2)
    return 2 * 6_371_000 * math.asin(math.sqrt(h))


def name_norm(name: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", name).lower().split())


def has_japanese(text: str | None) -> bool:
    return bool(text and _JA.search(text))


def place_id(source: str, key: str) -> str:
    """외부 키로 정하는 안정된 장소 ID. 같은 키는 재실행해도 같은 ID → ON CONFLICT (id)로 upsert."""
    return f"pl_{source}_{hashlib.sha1(key.encode('utf-8')).hexdigest()[:16]}"


def env_value(name: str) -> str:
    """환경변수, 없으면 backend/.env의 같은 이름 한 줄(app/db.py와 같은 방식). 값은 출력하지 않는다."""
    import os

    value = os.environ.get(name, "").strip()
    env_file = BACKEND / ".env"
    if not value and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, sep, v = line.partition("=")
            if sep and key.strip() == name:
                value = v.strip().strip('"').strip("'")
                break
    if not value:
        raise RuntimeError(f"{name}이(가) 비어 있습니다(환경변수 또는 backend/.env).")
    return value


def print_stats(label: str, stats: dict) -> None:
    print(f"[{label}] " + " · ".join(f"{k}={v}" for k, v in stats.items()))


def run_db(work) -> None:
    """work(conn)를 한 트랜잭션으로 실행한다. 실패하면 전부 되돌린다."""
    from app.db import connect

    with connect() as conn:
        with conn.transaction():
            work(conn)
