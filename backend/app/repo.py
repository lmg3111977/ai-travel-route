"""장소 저장소 인터페이스(5_구현계획: fixture와 DB를 바꿔 끼운다).

- FixtureRepository: app/fixtures/osaka_places.json(손으로 만든 장소). 시험·DB 없는 개발 서버·--fake 측정.
- DbRepository: Supabase. 활성 + 좌표 있는 장소를 전부 읽고(오사카 약 120곳) 필터는 파이썬 한 곳(recommend.filter_places)에서 한다.
구글 데이터 규칙: 좌표는 place.geom 또는 30일 안의 place_geo_cache만, 응답에만 싣고 rec_log에는 넣지 않는다.
"""
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

from app.contract import JST, Theme

EXCERPT_MAX = 300
FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "osaka_places.json"


@dataclass(frozen=True)
class PlaceRow:
    id: str
    name_ko: str
    name_local: str
    theme: Theme
    area: str | None
    price_band: int | None
    stay_min: int | None
    closed_days: tuple[int, ...] | None  # None = 모름, () = 휴무 없음
    is_community_pick: bool
    lesser_known: bool
    google_place_id: str | None
    lat: float
    lng: float
    excerpt: str | None = None      # 위키보이지 글 발췌(300자 이내)만
    source_url: str | None = None
    license: str | None = None


@dataclass(frozen=True)
class CityInfo:
    code: str
    name_ko: str
    bbox: dict
    start_points: dict  # {"namba": {"lat","lng"}, ...}


class Repository(Protocol):
    def cities(self) -> list[CityInfo]: ...
    def places(self, city: str) -> list[PlaceRow]: ...
    def save_rec_log(self, rec: dict) -> None: ...
    def count_service_recs_today(self) -> int: ...


def _row(d: dict) -> PlaceRow:
    cd = d.get("closed_days")
    excerpt = d.get("excerpt")
    return PlaceRow(
        id=d["id"], name_ko=d["name_ko"], name_local=d["name_local"], theme=d["theme"],
        area=d.get("area"), price_band=d.get("price_band"), stay_min=d.get("stay_min"),
        closed_days=None if cd is None else tuple(cd),
        is_community_pick=bool(d["is_community_pick"]), lesser_known=bool(d["lesser_known"]),
        google_place_id=d.get("google_place_id"), lat=float(d["lat"]), lng=float(d["lng"]),
        excerpt=excerpt[:EXCERPT_MAX] if excerpt else None,
        source_url=d.get("source_url"), license=d.get("license"),
    )


class FixtureRepository:
    def __init__(self, path: Path) -> None:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        c = data["city"]
        self._city = CityInfo(c["code"], c["name_ko"], c["bbox"], c["start_points"])
        self._places = [_row({**p, "name_local": p["name_ja"]}) for p in data["places"]]
        self.rec_logs: list[dict] = []

    def cities(self) -> list[CityInfo]:
        return [self._city]

    def places(self, city: str) -> list[PlaceRow]:
        return list(self._places) if city == self._city.code else []

    def save_rec_log(self, rec: dict) -> None:
        self.rec_logs.append(rec)

    def count_service_recs_today(self) -> int:
        today = datetime.now(JST).date()
        return sum(1 for r in self.rec_logs if not r["is_test"] and r["model"] != "fake"
                   and r["meta"]["llm_calls"] > 0 and r["created_at"].astimezone(JST).date() == today)


PLACES_SQL = """
SELECT p.id, COALESCE(p.name_ko, p.name_ja, p.name_en) AS name_ko,
       COALESCE(p.name_ja, p.name_en, p.name_ko) AS name_local,
       p.theme, p.area, p.price_band, p.stay_min, p.closed_days,
       p.is_community_pick, p.lesser_known, p.google_place_id,
       COALESCE(ST_Y(p.geom::geometry), c.lat) AS lat,
       COALESCE(ST_X(p.geom::geometry), c.lng) AS lng,
       t.body AS excerpt, t.source_url, t.license
FROM place p
LEFT JOIN place_geo_cache c
       ON c.google_place_id = p.google_place_id AND c.fetched_at > now() - interval '30 days'
LEFT JOIN LATERAL (
    SELECT body, source_url, license FROM place_text
    WHERE place_id = p.id AND source = 'wikivoyage' ORDER BY lang = 'en' DESC LIMIT 1
) t ON true
WHERE p.city = %s AND p.active AND p.theme IS NOT NULL
  AND (p.geom IS NOT NULL OR c.google_place_id IS NOT NULL)
"""

INSERT_REC_SQL = """
INSERT INTO rec_log (id, created_at, status, is_test, conditions, seed, candidate_ids, picked_ids,
                     result, fallback_reason, model, prompt_version, data_release, latency_ms,
                     first_place_ms, tokens, google_calls, meta)
VALUES (%(id)s, %(created_at)s, %(status)s, %(is_test)s, %(conditions)s, %(seed)s, %(candidate_ids)s,
        %(picked_ids)s, %(result)s, %(fallback_reason)s, %(model)s, %(prompt_version)s, %(data_release)s,
        %(latency_ms)s, %(first_place_ms)s, %(tokens)s, %(google_calls)s, %(meta)s)
"""

COUNT_TODAY_SQL = """
SELECT count(*) FROM rec_log
WHERE NOT is_test AND model <> 'fake' AND COALESCE((meta->>'llm_calls')::int, 0) > 0
  AND created_at >= (date_trunc('day', now() AT TIME ZONE 'Asia/Tokyo') AT TIME ZONE 'Asia/Tokyo')
"""

JSON_COLUMNS = ("conditions", "result", "tokens", "meta")


class DbRepository:
    """요청마다 연결을 연다(S3). 풀(A-10, 2~5)은 부하가 생기면 붙인다."""

    def __init__(self, url: str | None = None) -> None:
        self._url = url
        self._cities: list[CityInfo] | None = None  # city 표는 거의 안 바뀜 → 프로세스당 한 번만 읽음

    def _connect(self):
        from app import db
        return db.connect(self._url)

    def cities(self) -> list[CityInfo]:
        if self._cities is None:
            with self._connect() as conn:
                rows = conn.execute("SELECT code, name_ko, bbox, start_points FROM city ORDER BY code").fetchall()
            self._cities = [CityInfo(*r) for r in rows]
        return self._cities

    def places(self, city: str) -> list[PlaceRow]:
        with self._connect() as conn:
            cur = conn.execute(PLACES_SQL, (city,))
            cols = [d.name for d in cur.description]
            return [_row(dict(zip(cols, r))) for r in cur.fetchall()]

    def save_rec_log(self, rec: dict) -> None:
        from psycopg.types.json import Jsonb
        params = {**rec, **{k: Jsonb(rec[k]) if rec[k] is not None else None for k in JSON_COLUMNS}}
        with self._connect() as conn:
            conn.execute(INSERT_REC_SQL, params)

    def count_service_recs_today(self) -> int:
        with self._connect() as conn:
            return conn.execute(COUNT_TODAY_SQL).fetchone()[0]
