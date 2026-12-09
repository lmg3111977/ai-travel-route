"""API 계약 정본(D-035·D-040). 설계 문서와 다르면 이 파일이 정본이다.

프론트 타입은 core/src/contract.ts에 손으로 맞춰 둔다(자동 생성은 `~`).
"""
import os
import re
import time
import unicodedata
import uuid
from datetime import date, datetime, timedelta, timezone
from enum import StrEnum
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

JST = timezone(timedelta(hours=9))  # 일본은 서머타임이 없다

Theme = Literal["sight", "food", "cafe"]
Badge = Literal["community_pick", "lesser_known"]


def jst_today() -> date:
    return datetime.now(JST).date()


def new_rec_id() -> str:
    """UUIDv7(RFC 9562): 앞 48비트 = 유닉스 밀리초, 나머지는 무작위."""
    ms = time.time_ns() // 1_000_000
    b = bytearray(ms.to_bytes(6, "big") + os.urandom(10))
    b[6] = (b[6] & 0x0F) | 0x70  # version 7
    b[8] = (b[8] & 0x3F) | 0x80  # variant 10
    return str(uuid.UUID(bytes=bytes(b)))


# 장소 id(migrations/0001_baseline.sql place.id CHECK 'pl\_%'): 적재 스크립트는 pl_<출처>_<sha1 16자>, fixture는 pl_fx_NN
PlaceId = Annotated[str, StringConstraints(pattern=r"^pl_[A-Za-z0-9_]{1,60}$")]
EXCLUDE_MAX = 40  # R2: 브라우저가 모아 보내는 "이미 본 장소" 상한
MUST_VISIT_MAX = 3  # P4: 꼭 갈 곳 상한(요청 id + 입력 문장 이름 합계)


def _dedupe(v: list[str]) -> list[str]:
    return list(dict.fromkeys(v))


NOTE_MAX = 80  # R3 자유 입력 1줄(정리한 뒤 글자 수)
_URL_RE = re.compile(r"(?:https?://|(?<![A-Za-z0-9])www\.)\S*", re.IGNORECASE)


def clean_note(v: str | None) -> str | None:
    """R3: 제어문자·줄바꿈 → 공백, 보이지 않는 서식 문자(Cf) 삭제, URL 삭제, 연속 공백 하나로. 비면 None."""
    if v is None:
        return None
    v = "".join(" " if unicodedata.category(ch) == "Cc" else ch for ch in v
                if unicodedata.category(ch) != "Cf")
    v = re.sub(r"\s+", " ", _URL_RE.sub(" ", v)).strip()
    if len(v) > NOTE_MAX:
        raise ValueError(f"note must be at most {NOTE_MAX} characters after cleaning")
    return v or None


class RouteRequest(BaseModel):
    # 모르는 필드는 버린다(pydantic 기본 ignore). P1c(D-071 ⑩)로 없앤 start_time을 보내던 옛 화면은 이미 사라졌다
    # (디자인 쪽 배포 e4bb0059 뒤). start_time이 와도 이 기본 동작으로 무시된다.
    # P4(D-071 ④): start_point(난바·우메다 선택)를 없앴다 — 출발점은 서버가 문장·조건으로 고른다(RouteEvent.start).
    # 배포된 옛 화면이 start_point를 계속 보내도 같은 기본 동작으로 무시된다(한 배포 동안)
    city: Literal["osaka"] = "osaka"
    trip_date: date = Field(default_factory=lambda: jst_today() + timedelta(days=1))
    duration: Literal["half", "full"]
    budget: Literal["low", "mid", "high"]
    # 메인페이지(D-055): 입력 문장이 있고 동행을 기본값 그대로 두면 화면이 비워 보낸다. 비면 프롬프트 조건에서 뺀다(문장의 선호를 따름)
    companion: Literal["solo", "friends", "couple", "family"] | None = None
    themes: list[Theme] = Field(min_length=1, max_length=3)
    lesser_known: Literal["low", "mid", "high"]
    seed: int | None = Field(default=None, ge=0, lt=2**31)  # rec_log.seed는 int4
    turnstile_token: str | None = None  # S5부터 검사
    # R2a: 이미 본 장소(브라우저 메모리에만 있음, D-018). 추천 필터에서 뺀다. rec_log에는 개수만 남긴다
    exclude_ids: list[PlaceId] = Field(default_factory=list, max_length=EXCLUDE_MAX)
    # R3: 자유 입력 1줄(선호). 프롬프트에는 지시가 아닌 데이터 블록으로만 넣고, rec_log에는 길이만 남긴다
    note: str | None = Field(default=None, max_length=NOTE_MAX * 5)  # 정리 전 상한: 큰 입력은 정리 전에 거절
    # P2(D-071 ①③⑦, D-073): 기준 도시(auto = 코드가 고름, 지금은 오사카) · 이동 범위 3단계 · 걷기 적게.
    # 기본값이면 P2 전과 같은 결과(옛 화면이 보내지 않아도 됨)
    base_city: Literal["auto", "osaka"] = "auto"
    range: Literal["near", "city", "far"] = "city"  # 한 동네 위주 · 시내 곳곳 · 멀어도 괜찮아요
    less_walking: bool = False
    # P4(D-065): 꼭 갈 곳(우리 장소 id, 장소 검색 /api/places/search로 고름). 필터·이동 상한·방문 수와 상관없이 루트에 넣는다.
    # 입력 문장의 꼭 갈 곳 이름과 합쳐 최대 MUST_VISIT_MAX곳(중복은 서버가 합침)
    must_visit: list[PlaceId] = Field(default_factory=list, max_length=MUST_VISIT_MAX)

    _clean_note = field_validator("note")(clean_note)

    @field_validator("trip_date")
    @classmethod
    def _date_window(cls, v: date) -> date:
        today = jst_today()
        if not today <= v <= today + timedelta(days=90):
            raise ValueError("trip_date must be within today..today+90 (JST)")
        return v

    _dedupe_exclude = field_validator("exclude_ids")(_dedupe)
    _dedupe_must = field_validator("must_visit")(_dedupe)

    @field_validator("themes")
    @classmethod
    def _unique_themes(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("themes must not repeat")
        return v


class LatLng(BaseModel):
    lat: float
    lng: float


class City(BaseModel):
    """GET /api/cities 항목: 도시 목록·지도 범위·출발 지점 후보."""
    code: str
    name_ko: str
    bbox: dict[str, float]            # min_lat·max_lat·min_lng·max_lng
    start_points: dict[str, LatLng]   # namba·umeda


class ErrorCode(StrEnum):
    RATE_LIMITED = "RATE_LIMITED"            # 429, 스트림 열기 전
    DAILY_CAP = "DAILY_CAP"                  # 429, 스트림 열기 전(서비스 일일 상한·구글 호출 카운터)
    BOT_CHECK_FAILED = "BOT_CHECK_FAILED"    # 403, 스트림 열기 전(Turnstile 실패·토큰 없음, S5)
    INVALID_REQUEST = "INVALID_REQUEST"      # 422
    NOT_ENOUGH_CANDIDATES = "NOT_ENOUGH_CANDIDATES"  # 스트림 안 error, 바꾸기(replace)는 409
    REC_NOT_FOUND = "REC_NOT_FOUND"          # 404, 바꾸기: rec_id가 없거나 done이 아니거나 24시간이 지남. 의견(L7): 없거나 done이 아님
    UPSTREAM_TIMEOUT = "UPSTREAM_TIMEOUT"    # 서버 마감 50초
    INTERNAL = "INTERNAL"


class AcceptedEvent(BaseModel):
    type: Literal["accepted"] = "accepted"
    rec_id: str


class StageEvent(BaseModel):
    type: Literal["stage"] = "stage"
    name: Literal["filtering", "selecting", "checking", "routing", "writing"]


class PlaceEvent(BaseModel):
    type: Literal["place"] = "place"
    id: str
    name_ko: str
    name_local: str
    theme: Theme
    lat: float
    lng: float
    badges: list[Badge] = []
    price_band: int | None = None
    closed_unknown: bool = False
    google_place_id: str | None = None


class PlaceRemovedEvent(BaseModel):
    type: Literal["place_removed"] = "place_removed"
    id: str
    reason: Literal["closed"]  # P1c(D-071 ⑩): 시간 때문에 빼는 일 없음('time' 삭제). D-068 뒤로는 보내지 않음


class Leg(BaseModel):
    # 파이썬 예약어라 from_로 받지만, 보낼 때는 계약 이름 "from"으로 내보낸다
    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)

    from_: str = Field(alias="from")  # 'start' 또는 장소 id
    to: str
    mode: Literal["walk", "transit_est"]
    minutes: int
    meters: int
    polyline: str | None = None
    estimated: bool
    maps_url: str | None = None


class StartPoint(BaseModel):
    """P4: 서버가 고른 출발점(구간 'start'의 위치). code = 지명 코드(note_parser.AREAS, 예: namba·umeda·shinsaibashi).
    좌표는 도시 출발 지점(city.start_points)이나 역·공개 지도 기준 대표 좌표(구글 값 아님)."""
    code: str
    name_ko: str
    lat: float
    lng: float


class RouteEvent(BaseModel):
    type: Literal["route"] = "route"
    order: list[str]
    legs: list[Leg]  # P1c(D-071 ⑩): 시각 없는 순서표 — timeline(도착·출발 시각) 삭제
    start: StartPoint | None = None  # P4: 출발 핀 'S'·출발지 이름용(옛 화면은 무시)


class Attribution(BaseModel):
    url: str
    license: str
    modified: bool


class IntroEvent(BaseModel):
    type: Literal["intro"] = "intro"
    id: str
    text: str
    basis: Literal["wikivoyage", "template"]
    attribution: Attribution | None = None


class MustVisitClosed(BaseModel):
    id: str
    name_ko: str
    weekday: int  # ISO 1=월~7=일(여행 날짜의 요일)


class DoneEvent(BaseModel):
    type: Literal["done"] = "done"
    rec_id: str
    fallback: bool = False
    # R1(D-058 ②): 메모(note)가 있었지만 후보 고르기에 쓰지 못함(임베딩 실패·장소 벡터 없음) → 화면에 짧은 안내.
    # 메모는 여전히 Claude 프롬프트에는 들어간다. 메모가 없으면 false
    note_unused: bool = False
    # P2: 후보가 모자라 푼 조건(푼 순서). radius = 반경을 넓힘 · leg_cap = 한 번 이동 상한을 늘림 · count = 장소 수를 줄임.
    # 안내 문구는 화면이 코드로 정한다. 풀지 않았으면 빈 목록
    relaxed: list[Literal["radius", "leg_cap", "count"]] = []
    # P4(D-065): 꼭 갈 곳 안내(안내 문구는 화면이 코드로 정한다, 없으면 빈 목록).
    # must_visit_closed = 여행 날짜 요일에 쉬는 꼭 갈 곳(빼지 않고 루트에 넣은 채 사실만 알림).
    # must_visit_unmatched = 찾지 못한 꼭 갈 곳(요청 id가 없거나 비활성이면 그 id, 입력 문장의 이름이 우리 장소와 안 맞으면 그 이름)
    must_visit_closed: list[MustVisitClosed] = []
    must_visit_unmatched: list[str] = []


class ErrorEvent(BaseModel):
    type: Literal["error"] = "error"
    code: ErrorCode
    hint: str = ""
    # DAILY_CAP일 때만: service = 서비스 일일 추천 상한(JST 자정), google = 구글 호출 카운터(LA 자정).
    # 없으면(None) 본문에서 빠진다(예전 클라이언트와 호환).
    cap: Literal["service", "google"] | None = None


Event = Annotated[
    Union[AcceptedEvent, StageEvent, PlaceEvent, PlaceRemovedEvent,
          RouteEvent, IntroEvent, DoneEvent, ErrorEvent],
    Field(discriminator="type"),
]


class ReplaceRequest(BaseModel):
    """R2b POST /api/routes/replace. kept_ids = 지금 루트의 장소 id(방문 순서, replace_id 포함).
    Claude를 부르지 않는다: 그 rec의 후보(rec_log.candidate_ids) 중 같은 테마·안 쓴 곳으로 바꾼다."""
    rec_id: uuid.UUID
    replace_id: PlaceId
    kept_ids: list[PlaceId] = Field(min_length=1, max_length=7)  # 장소 최대 7곳(정본 3번)
    exclude_ids: list[PlaceId] = Field(default_factory=list, max_length=EXCLUDE_MAX)

    _dedupe_exclude = field_validator("exclude_ids")(_dedupe)

    @field_validator("kept_ids")
    @classmethod
    def _unique_kept(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("kept_ids must not repeat")
        return v

    @model_validator(mode="after")
    def _in_route(self) -> "ReplaceRequest":
        if self.replace_id not in self.kept_ids:
            raise ValueError("replace_id must be one of kept_ids")
        return self


COMMENT_NOTE_MAX = 500  # [제안] 별점 3점 이하 글 의견(정리한 뒤 글자 수, migrations/0007 CHECK와 같음)
REPORT_NOTE_MAX = 300  # [제안] '그 밖의 문제' 신고 글(정리한 뒤 글자 수, migrations/0005 CHECK와 같음)
ReportReason = Literal["closed", "location", "intro", "other"]  # 문 닫음·없어짐 / 위치가 다름 / 소개가 틀림 / 그 밖


def clean_report_note(v):
    """신고 글: 제어문자·줄바꿈 → 공백, 보이지 않는 서식 문자(Cf) 삭제, 연속 공백 하나로. 비면 None. 글이 아니면 그대로(타입 검사가 거절)."""
    if not isinstance(v, str):
        return v
    v = "".join(" " if unicodedata.category(ch) == "Cc" else ch for ch in v if unicodedata.category(ch) != "Cf")
    return re.sub(r"\s+", " ", v).strip() or None


class FeedbackRequest(BaseModel):
    """L7 POST /api/feedback(응답 204, 본문 없음). 별점(stars 0.5~5, 반 개 단위)은 rec마다 하나(첫 별점 유지,
    다시 보내도 204), 신고는 rec·장소마다 한 행(나중 사유·글이 바꿈). place_id는 그 rec의 후보여야 한다(아니면 422).
    글(note)은 '그 밖의 문제'(reason=other) 신고(정리한 뒤 300자까지)와 글 의견(kind=comment, 필수, 500자까지, rec마다 첫 글 유지)에만.
    모르는 필드는 받지 않는다(extra=forbid)."""
    model_config = ConfigDict(extra="forbid")

    rec_id: uuid.UUID
    kind: Literal["rating", "report", "comment"]
    stars: float | None = Field(default=None, ge=0.5, le=5, multiple_of=0.5, strict=True)
    place_id: PlaceId | None = None
    reason: ReportReason | None = None
    note: str | None = Field(default=None, max_length=COMMENT_NOTE_MAX)

    _clean_note = field_validator("note", mode="before")(clean_report_note)

    @model_validator(mode="after")
    def _fields_of_kind(self) -> "FeedbackRequest":
        report = self.place_id is not None, self.reason is not None
        if (self.kind == "rating") != (self.stars is not None):
            raise ValueError("stars is required for rating and only for rating")
        if self.kind == "report" and not all(report):
            raise ValueError("report needs place_id and reason")
        if self.kind != "report" and any(report):
            raise ValueError("place_id and reason are only for report")
        if self.kind == "comment" and self.note is None:
            raise ValueError("comment needs a note")
        if self.kind == "rating" and self.note is not None:
            raise ValueError("note is not for rating")
        if self.kind == "report" and self.note is not None:
            if self.reason != "other":
                raise ValueError("note is only for report with reason other")
            if len(self.note) > REPORT_NOTE_MAX:
                raise ValueError(f"report note must be at most {REPORT_NOTE_MAX} characters")
        return self


PLACE_QUERY_MAX = 50  # P4 장소 검색 글자 수 상한


class PlaceSearchItem(BaseModel):
    """P4 GET /api/places/search 항목(꼭 갈 곳 고르기). 우리 장소만 찾는다(구글 호출 없음)."""
    id: str
    name_ko: str
    name_local: str
    theme: Theme
    area: str | None = None


class ReplaceResponse(BaseModel):
    """바꾼 장소 + 그 소개(템플릿) + 다시 계산한 루트(순서·구간 전체)."""
    rec_id: str
    replaced_id: str
    place: PlaceEvent
    intro: IntroEvent
    route: RouteEvent
