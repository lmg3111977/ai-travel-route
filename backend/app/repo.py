"""장소 저장소 인터페이스(5_구현계획: fixture와 DB를 바꿔 끼운다).

- FixtureRepository: app/fixtures/osaka_places.json(손으로 만든 장소). 시험·DB 없는 개발 서버·--fake 측정.
  3차 T1-2: 다른 도시(CityData: 도시 정보·장소·역)를 더 받을 수 있다(오프라인 다도시 시험). 기본 생성자는 오사카만.
- DbRepository: Supabase. 활성 + 좌표 있는 장소를 전부 읽고(오사카 약 120곳) 필터는 파이썬 한 곳(recommend.filter_places)에서 한다.
- cities(): 서비스 중인(활성) 도시만. city.active 등 확장 열(migrations/0008)이 아직 없는 DB면 옛 질의로 전부 읽는다
  (0008 전에는 오사카 한 곳뿐 — 백엔드를 0008보다 먼저 배포해도 깨지지 않게).
- 역(R5 전철 추정): DB가 있으면 station 표, 표가 없거나 비었거나 읽기 실패면 그 도시 fixture(app/fixtures/{city}_stations.json,
  파일이 없으면 경고 후 역 없음 — 직선 추정).
구글 데이터 규칙: 좌표는 place.geom 또는 30일 안의 place_geo_cache만, 응답에만 싣고 rec_log에는 넣지 않는다.
"""
import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol

from app.contract import Theme

EXCERPT_MAX = 300
REC_REPLACE_TTL = timedelta(hours=24)  # [제안] R2b: 이만큼 지난 추천은 바꾸기에 쓰지 않는다
FIXTURE_REC_KEEP = 200                 # DB 없는 개발 서버가 메모리에 보관하는 최근 rec 수
FIXTURE_PATH = Path(__file__).resolve().parent / "fixtures" / "osaka_places.json"


def station_fixture_path(city: str) -> Path:
    """도시별 역 fixture(scripts/build_stations.py --fixture가 만드는 파일)."""
    return FIXTURE_PATH.parent / f"{city}_stations.json"


STATION_FIXTURE_PATH = station_fixture_path("osaka")

log = logging.getLogger(__name__)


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
class StationRow:
    id: str
    name_ja: str
    name_ko: str | None
    lat: float
    lng: float
    lines: tuple[str, ...] = ()  # 노선 이름(모르면 빈 값 → 환승 여부 모름)


def load_station_fixture(path: Path, city: str) -> list[StationRow]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data["city"] != city:
        return []
    return [StationRow(s["id"], s["name_ja"], s.get("name_ko"), float(s["lat"]), float(s["lng"]),
                       tuple(s.get("lines") or ())) for s in data["stations"]]


def fallback_stations(city: str) -> list[StationRow]:
    """DB 역을 못 읽을 때 그 도시 역 fixture. 파일이 없으면(그 도시 fixture를 아직 안 만듦) 경고 후 빈 목록(직선 추정)."""
    path = station_fixture_path(city)
    if not path.exists():
        log.warning("%s 역 fixture 없음(%s) — 역 없이 직선 추정", city, path.name)
        return []
    rows = load_station_fixture(path, city)
    if not rows:  # 파일은 있는데 역이 없음(city 값이 다른 도시 등) — 조용히 직선 추정이 되지 않게
        log.warning("%s 역 fixture(%s)에 그 도시 역이 없음 — 역 없이 직선 추정", city, path.name)
    return rows


@dataclass(frozen=True)
class CityInfo:
    code: str
    name_ko: str
    bbox: dict
    start_points: dict  # {"namba": {"lat","lng"}, ...}
    # 3차 T1-2(D-060 ⑤, migrations/0008): 나라·시간대·통화·현지어·활성. 기본값 = 일본(0008 전 DB·옛 fixture)
    country_code: str = "JP"
    timezone: str = "Asia/Tokyo"
    currency: str = "JPY"
    local_lang: str = "ja"
    active: bool = True


@dataclass(frozen=True)
class CityData:
    """FixtureRepository에 더하는 도시 하나(오프라인 다도시 시험). active=False인 도시는 cities()에 나오지 않는다."""
    info: CityInfo
    places: Sequence["PlaceRow"]
    stations: Sequence["StationRow"] = ()


class Repository(Protocol):
    def cities(self) -> list[CityInfo]: ...
    def places(self, city: str) -> list[PlaceRow]: ...
    def stations(self, city: str) -> list[StationRow]: ...
    def save_rec_log(self, rec: dict) -> None: ...
    def place_vectors(self, city: str, model: str) -> dict[str, list[float]]:
        """R1: 그 모델로 만든 장소 벡터 {place id: 벡터}. 없으면 빈 dict."""
        ...
    def get_rec_log(self, rec_id: str) -> dict | None:
        """바꾸기(R2b)용: done이고 24시간 안의 rec의 id·conditions·candidate_ids·result. 없으면 None."""
        ...
    def rec_place_ids(self, rec_id: str) -> set[str] | None:
        """의견(L7)용: done인 rec의 후보·선택 장소 id(바꾸기로 들어온 곳 포함). rec이 없거나 done이 아니면 None."""
        ...
    def save_feedback(self, fb: dict) -> None:
        """의견 한 행(rec_id·kind·stars·place_id·reason·note·created_at). 별점·글 의견은 rec마다 하나(첫 값 유지),
        신고는 rec·장소마다 한 행(나중 사유·글이 바꿈, 단 closed는 덮어쓰지 않음 D-068)."""
        ...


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
    def __init__(self, path: Path, stations_path: Path = STATION_FIXTURE_PATH, *, more: Sequence[CityData] = ()) -> None:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        c = data["city"]
        self._city = CityInfo(c["code"], c["name_ko"], c["bbox"], c["start_points"])
        self._places = [_row({**p, "name_local": p["name_ja"]}) for p in data["places"]]
        self._stations_path = stations_path
        self._more = {m.info.code: m for m in more}
        self.rec_logs: list[dict] = []
        self._feedback: dict[tuple[str, str], dict] = {}  # (rec_id, 신고면 place_id·아니면 kind) → 행

    def stations(self, city: str) -> list[StationRow]:
        if city in self._more:
            return list(self._more[city].stations)
        return load_station_fixture(self._stations_path, city)

    def cities(self) -> list[CityInfo]:
        return [self._city, *(m.info for m in self._more.values() if m.info.active)]

    def places(self, city: str) -> list[PlaceRow]:
        if city in self._more:
            return list(self._more[city].places)
        return list(self._places) if city == self._city.code else []

    def place_vectors(self, city: str, model: str) -> dict[str, list[float]]:
        """fixture는 가짜 임베딩 모델일 때만 그 자리에서 만든다(DB 없는 개발 서버·시험·--fake 측정)."""
        from app import embed
        if model != embed.FAKE_MODEL:
            return {}
        rows = self.places(city)
        texts = [embed.place_text(r.name_ko, r.name_local, r.theme, r.area, r.excerpt) for r in rows]
        return dict(zip((r.id for r in rows), embed.FakeEmbedder().embed_sync(texts)))

    def save_rec_log(self, rec: dict) -> None:
        self.rec_logs.append(rec)
        del self.rec_logs[:-FIXTURE_REC_KEEP]
        kept = {r["id"] for r in self.rec_logs}  # DB의 ON DELETE CASCADE처럼 밀려난 rec의 의견도 버린다
        self._feedback = {k: v for k, v in self._feedback.items() if k[0] in kept}

    def rec_place_ids(self, rec_id: str) -> set[str] | None:
        rec = next((r for r in reversed(self.rec_logs) if r["id"] == rec_id and r["status"] == "done"), None)
        if rec is None:
            return None
        return {*(rec.get("candidate_ids") or ()), *(rec.get("picked_ids") or ())}

    def save_feedback(self, fb: dict) -> None:
        key = (fb["rec_id"], fb["place_id"] if fb["kind"] == "report" else fb["kind"])
        if fb["kind"] in ("rating", "comment") and key in self._feedback:
            return  # 별점·글 의견은 첫 값 유지(INSERT_*_SQL의 DO NOTHING과 같음)
        if fb["kind"] == "report" and self._feedback.get(key, {}).get("reason") == "closed":
            return  # D-068: 폐업 신고는 나중 사유로 덮어쓰지 않는다(UPSERT_REPORT_SQL의 WHERE와 같음)
        self._feedback[key] = dict(fb)

    def feedback_rows(self) -> list[dict]:
        return list(self._feedback.values())

    def get_rec_log(self, rec_id: str) -> dict | None:
        since = datetime.now(timezone.utc) - REC_REPLACE_TTL
        return next((r for r in reversed(self.rec_logs)
                     if r["id"] == rec_id and r["status"] == "done" and r["created_at"] > since), None)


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

# 활성 도시만(0008). 확장 열이 없는 DB(0008 전)는 CITIES_OLD_SQL로
CITIES_SQL = """
SELECT code, name_ko, bbox, start_points, country_code, timezone, currency, local_lang, active
FROM city WHERE active ORDER BY code
"""
CITIES_OLD_SQL = "SELECT code, name_ko, bbox, start_points FROM city ORDER BY code"

INSERT_REC_SQL = """
INSERT INTO rec_log (id, created_at, status, is_test, conditions, seed, candidate_ids, picked_ids,
                     result, fallback_reason, model, prompt_version, data_release, latency_ms,
                     first_place_ms, tokens, google_calls, meta)
VALUES (%(id)s, %(created_at)s, %(status)s, %(is_test)s, %(conditions)s, %(seed)s, %(candidate_ids)s,
        %(picked_ids)s, %(result)s, %(fallback_reason)s, %(model)s, %(prompt_version)s, %(data_release)s,
        %(latency_ms)s, %(first_place_ms)s, %(tokens)s, %(google_calls)s, %(meta)s)
"""

JSON_COLUMNS = ("conditions", "result", "tokens", "meta")

STATIONS_SQL = """
SELECT id, name_ja, name_ko, ST_Y(geom::geometry) AS lat, ST_X(geom::geometry) AS lng, lines
FROM station WHERE city = %s
"""

VECTORS_SQL = """
SELECT id, embedding::text FROM place
WHERE city = %s AND active AND embedding IS NOT NULL AND embedding_model = %s
"""

GET_REC_SQL = """
SELECT id::text, conditions, candidate_ids, result FROM rec_log
WHERE id = %s AND status = 'done' AND created_at > now() - %s
"""

REC_IDS_SQL = """
SELECT candidate_ids, picked_ids FROM rec_log WHERE id = %s AND status = 'done'
"""

# 부분 유일 인덱스(migrations/0003·0004)와 같은 조건이어야 ON CONFLICT가 그 인덱스를 고른다
INSERT_RATING_SQL = """
INSERT INTO feedback (rec_id, kind, stars, created_at) VALUES (%(rec_id)s, 'rating', %(stars)s, %(created_at)s)
ON CONFLICT (rec_id) WHERE kind = 'rating'
DO NOTHING
"""
INSERT_COMMENT_SQL = """
INSERT INTO feedback (rec_id, kind, note, created_at) VALUES (%(rec_id)s, 'comment', %(note)s, %(created_at)s)
ON CONFLICT (rec_id) WHERE kind = 'comment'
DO NOTHING
"""
UPSERT_REPORT_SQL = """
INSERT INTO feedback (rec_id, kind, place_id, reason, note, created_at)
VALUES (%(rec_id)s, 'report', %(place_id)s, %(reason)s, %(note)s, %(created_at)s)
ON CONFLICT (rec_id, place_id) WHERE kind = 'report'
DO UPDATE SET reason = EXCLUDED.reason, note = EXCLUDED.note, created_at = EXCLUDED.created_at
WHERE feedback.reason <> 'closed'
"""


class DbRepository:
    """연결은 프로세스당 작은 풀(db.connection, A-10)에서 빌린다."""

    def __init__(self, url: str | None = None) -> None:
        self._url = url
        self._cities: list[CityInfo] | None = None  # city 표는 거의 안 바뀜 → 프로세스당 한 번만 읽음
        self._stations: dict[str, list[StationRow]] = {}  # station 표도 적재 때만 바뀜 → 도시별 한 번만

    def _connect(self):
        from app import db
        return db.connection(self._url)

    def cities(self) -> list[CityInfo]:
        """활성 도시(0008). 확장 열이 아직 없으면(0008 적용 전, 예상된 상태) 옛 질의로 — 그때 city 표는 오사카뿐."""
        if self._cities is None:
            try:
                with self._connect() as conn:
                    rows = conn.execute(CITIES_SQL).fetchall()
            except Exception as e:
                import psycopg
                if not isinstance(e, psycopg.errors.UndefinedColumn):
                    raise
                log.warning("city 확장 열 없음(0008 적용 전) — 옛 도시 질의로 읽음")
                with self._connect() as conn:  # 실패한 트랜잭션은 블록을 나가며 되돌렸으니 새로 빌린다
                    rows = conn.execute(CITIES_OLD_SQL).fetchall()
            self._cities = [CityInfo(*r) for r in rows]
        return self._cities

    def places(self, city: str) -> list[PlaceRow]:
        with self._connect() as conn:
            cur = conn.execute(PLACES_SQL, (city,))
            cols = [d.name for d in cur.description]
            return [_row(dict(zip(cols, r))) for r in cur.fetchall()]

    def stations(self, city: str) -> list[StationRow]:
        """DB station 표. 표가 아직 없거나(스키마 적용 전) 비었거나 읽기에 실패하면 fixture로(캐시하지 않아 적재 뒤 바로 DB로 바뀜)."""
        if city in self._stations:
            return self._stations[city]
        try:
            with self._connect() as conn:
                rows = conn.execute(STATIONS_SQL, (city,)).fetchall()
        except Exception as e:
            import psycopg
            if isinstance(e, psycopg.errors.UndefinedTable):  # 스키마 적용 전(예상된 상태)
                log.warning("station 표 없음(스키마 적용 전) — 역 fixture로 추정")
            else:  # 권한·SQL·연결 문제는 숨기지 않는다(서비스는 fixture로 계속)
                log.error("station 표 읽기 실패 — 역 fixture로 추정", exc_info=True)
            return fallback_stations(city)
        if not rows:
            log.warning("station 표에 %s 역이 없음 — 역 fixture로 추정", city)
            return fallback_stations(city)
        self._stations[city] = [StationRow(r[0], r[1], r[2], float(r[3]), float(r[4]), tuple(r[5] or ()))
                                for r in rows]
        return self._stations[city]

    def place_vectors(self, city: str, model: str) -> dict[str, list[float]]:
        """R1 장소 벡터(embedding 열, migrations/0002). 열이 아직 없으면(적용 전) 빈 dict → 무작위 순서로 진행."""
        try:
            with self._connect() as conn:
                rows = conn.execute(VECTORS_SQL, (city, model)).fetchall()
        except Exception as e:
            import psycopg
            if isinstance(e, psycopg.errors.UndefinedColumn):
                log.warning("place.embedding 열 없음(0002 적용 전) — 벡터 없이 진행")
                return {}
            raise
        return {pid: json.loads(text) for pid, text in rows}  # pgvector 글자 표현 '[0.1,0.2,…]'은 JSON 배열과 같다

    def save_rec_log(self, rec: dict) -> None:
        from psycopg.types.json import Jsonb
        params = {**rec, **{k: Jsonb(rec[k]) if rec[k] is not None else None for k in JSON_COLUMNS}}
        with self._connect() as conn:
            conn.execute(INSERT_REC_SQL, params)

    def get_rec_log(self, rec_id: str) -> dict | None:
        with self._connect() as conn:
            row = conn.execute(GET_REC_SQL, (rec_id, REC_REPLACE_TTL)).fetchone()
        if row is None:
            return None
        return dict(zip(("id", "conditions", "candidate_ids", "result"), row))

    def rec_place_ids(self, rec_id: str) -> set[str] | None:
        with self._connect() as conn:
            row = conn.execute(REC_IDS_SQL, (rec_id,)).fetchone()
        return None if row is None else {*(row[0] or ()), *(row[1] or ())}

    def save_feedback(self, fb: dict) -> None:
        with self._connect() as conn:
            conn.execute({"report": UPSERT_REPORT_SQL, "comment": INSERT_COMMENT_SQL}.get(fb["kind"], INSERT_RATING_SQL), fb)
