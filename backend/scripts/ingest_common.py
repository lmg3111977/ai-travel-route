"""S2a 적재 스크립트 공통: 도시 설정(오사카·도쿄), 이름 정규화, 장소 ID, DB 실행."""
import hashlib
import math
import re
import sys
import unicodedata
from dataclasses import dataclass
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

CITY = "osaka"
# S0 집계(내 지도 오사카 48곳)를 다시 만드는 범위. migrations/0001_baseline.sql의 city 시드와 같아야 한다(시험이 검사).
OSAKA_BBOX = {"min_lat": 34.55, "max_lat": 34.78, "min_lng": 135.35, "max_lng": 135.62}
# 출발 지점(migrations/0001_baseline.sql city 시드와 같아야 한다, 시험이 검사).
START_POINTS = {"namba": {"lat": 34.6664, "lng": 135.5010}, "umeda": {"lat": 34.7025, "lng": 135.4959}}



@dataclass(frozen=True)
class City:
    """적재 스크립트가 도시마다 다르게 쓰는 값. seed 파일은 seed_prefix로 도시별로 나눈다(오사카는 접두어 없음)."""
    code: str
    bbox: dict
    start_points: dict
    wikivoyage_main: str
    stations_fixture: str
    seed_prefix: str

    def seed_path(self, name: str) -> Path:
        return BACKEND / "seed" / f"{self.seed_prefix}{name}"


CITIES = {
    "osaka": City("osaka", OSAKA_BBOX, START_POINTS, "Osaka", "osaka_stations.json", ""),
    # [제안] 3차 T1 도쿄 23구 중심. 출발 지점은 신주쿠·시부야·도쿄역·아사쿠사.
    "tokyo": City("tokyo", {"min_lat": 35.53, "max_lat": 35.82, "min_lng": 139.56, "max_lng": 139.92},
                  {"shinjuku": {"lat": 35.6896, "lng": 139.7006}, "shibuya": {"lat": 35.6580, "lng": 139.7016},
                   "tokyo": {"lat": 35.6812, "lng": 139.7671}, "asakusa": {"lat": 35.7148, "lng": 139.7967}},
                  "Tokyo", "tokyo_stations.json", "tokyo_"),
}


def get_city(code: str) -> City:
    if code not in CITIES:
        raise ValueError(f"지원하지 않는 도시 코드: {code!r} (가능: {', '.join(sorted(CITIES))})")
    return CITIES[code]


def add_city_arg(ap) -> None:
    """모든 적재 스크립트의 --city(기본 osaka — 예전 명령 그대로 동작)."""
    ap.add_argument("--city", default=CITY, choices=sorted(CITIES), help=f"도시 코드(기본 {CITY})")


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
    """환경변수, 없으면 backend/.env의 같은 이름 한 줄(app/db.env_file_value). 값은 출력하지 않는다."""
    import os

    from app.db import env_file_value

    value = os.environ.get(name, "").strip() or env_file_value(name)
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
