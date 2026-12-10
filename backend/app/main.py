import asyncio
import contextlib
import hmac
import logging
import os
import re
import threading
import time
from collections.abc import AsyncIterable
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.sse import EventSourceResponse, ServerSentEvent

from app import db, embed, guard, jobs, llm, logs, pipeline, recommend, replace, routing
from app.contract import (
    CITY_CODE_PATTERN, HINT_ERROR, PLACE_QUERY_MAX, REGIONS, City, ErrorCode, ErrorEvent, FeedbackRequest, PlaceSearchItem,
    ReplaceRequest, ReplaceResponse, RouteRequest,
)
from app.repo import FIXTURE_PATH, DbRepository, FixtureRepository
from app.status import GooglePlaceStatus

PIPELINE_MODEL = "haiku"  # D-041

logs.setup()  # Cloud Run이면 JSON 한 줄(Error Reporting 형식), 로컬은 사람이 읽는 형식
log = logging.getLogger(__name__)


def parse_origins(raw: str) -> list[str]:
    return [o.strip() for o in raw.split(",") if o.strip()]


def allowed_origins(env) -> list[str]:
    """Cloud Run(K_SERVICE가 있음)에서 ALLOWED_ORIGINS를 빠뜨리면 조용히 localhost로 바뀌지 않게 시작을 막는다."""
    raw = env.get("ALLOWED_ORIGINS", "")
    if not raw and env.get("K_SERVICE"):
        raise RuntimeError("ALLOWED_ORIGINS must be set on Cloud Run")
    return parse_origins(raw or "http://localhost:5173")


def build_services(env) -> pipeline.Services:
    """DATABASE_URL이 있으면 DB, 없으면 fixture(손으로 만든 36곳). LLM_MODE·GOOGLE_MODE(Routes 도보)·EMBED_MODE(R1)는 기본 fake."""
    repo = DbRepository(env["DATABASE_URL"]) if env.get("DATABASE_URL") else FixtureRepository(FIXTURE_PATH)
    model = llm.MODELS[PIPELINE_MODEL]
    mode = env.get("LLM_MODE", "fake")
    if mode == "live":
        the_llm, label = llm.AnthropicLLM(api_key=env.get("ANTHROPIC_API_KEY")), model.model_id
    else:
        the_llm, label = llm.get_llm({"LLM_MODE": mode}), "fake"
    google_mode = env.get("GOOGLE_MODE", "fake")
    if google_mode == "live":
        walker = routing.GoogleWalkRouter(env["GOOGLE_MAPS_SERVER_KEY"])
    elif google_mode == "fake":
        walker = routing.FakeWalkRouter()
    else:
        raise ValueError(f"GOOGLE_MODE must be fake or live, got {google_mode!r}")
    embed_settings = embed.EmbedSettings.from_env(env)  # R1: EMBED_MODE·MMR_LAMBDA·MMR_NOISE 범위 검사(틀리면 시작 안 함)
    embedder = embed.VoyageEmbedder(env.get("VOYAGE_API_KEY", "")) if embed_settings.mode == "live"         else embed.FakeEmbedder()
    return pipeline.Services(repo=repo, llm=the_llm, model=model, walker=walker,
                             llm_label=label, embedder=embedder, embed_settings=embed_settings)


@lru_cache(maxsize=1)
def get_services() -> pipeline.Services:
    return build_services(os.environ)


get_services()  # 설정 오류(LLM_MODE·GOOGLE_MODE·키)면 첫 요청이 아니라 서버 시작에서 멈춘다


class CatchUnhandled:
    """처리 안 된 예외를 ERROR(스택 포함, 메서드·경로)로 한 번만 남기고 500 INTERNAL로 답한다.
    응답이 이미 시작됐으면(스트림 도중) 로그만 남긴다. uvicorn이 같은 예외를 여러 줄 텍스트로 또 찍지 않게 다시 던지지 않는다.
    CORS 안쪽에 두어 500에도 허용 헤더가 붙는다."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started = False

        async def send_tracked(message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, send_tracked)
        except Exception:
            log.exception("처리 안 된 예외 %s %s", scope.get("method"), scope.get("path"))
            if not started:
                await error_response(500, ErrorCode.INTERNAL, "잠시 뒤 다시 시도해 주세요")(scope, receive, send)
            else:  # 시작된 응답은 닫아 준다(uvicorn이 '응답 미완료'를 또 찍지 않게)
                with contextlib.suppress(Exception):
                    await send({"type": "http.response.body", "body": b"", "more_body": False})


app = FastAPI(title="AI 여행 루트 API")
app.add_middleware(CatchUnhandled)  # 먼저 넣은 것이 안쪽: CORS가 바깥
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins(os.environ),
    allow_methods=["GET", "POST"],
    allow_headers=["content-type"],
)


def error_response(status: int, code: ErrorCode, hint: str = "", cap: str | None = None) -> JSONResponse:
    body = ErrorEvent(code=code, hint=hint, cap=cap).model_dump(mode="json", exclude_none=True)
    return JSONResponse(body, status_code=status)


FIELD_KO = {"city": "도시", "trip_date": "여행 날짜", "duration": "기간",
            "start_point": "출발 지점", "budget": "예산", "companion": "동행", "themes": "테마",
            "lesser_known": "덜 알려진 곳 비율", "seed": "seed", "turnstile_token": "확인 토큰",
            "exclude_ids": "이미 본 장소", "rec_id": "추천 번호", "replace_id": "바꿀 장소", "kept_ids": "지금 루트",
            "note": "하고 싶은 것", "kind": "의견 종류", "stars": "별점", "place_id": "신고할 장소", "reason": "신고 사유",
            "base_city": "기준 도시", "range": "이동 범위", "less_walking": "걷기 적게",
            "must_visit": "꼭 갈 곳", "custom_must_visit": "꼭 갈 곳", "custom_places": "꼭 갈 곳", "q": "장소 이름", "limit": "검색 개수",
            "days": "여행 일수", "regions": "여행 지역", "day": "바꿀 날"}


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    """화면에 그대로 보이는 안내라 필드 이름을 조건 입력 화면의 한국어 이름으로 바꾼다(모르는 필드는 '요청 형식').
    P5: 계약이 한국어 안내를 단 오류(HINT_ERROR, 예: 여러 지역은 여러 날에서만)는 항목 이름 뒤에 ' — 안내'로 붙인다."""
    names, notes = [], []
    for e in exc.errors():
        loc = e["loc"][1:]
        # 모르는 필드(extra=forbid, 예: 의견 요청의 자유 글)는 같은 이름의 조건 화면 칸이 아니라 '요청 형식'
        name = FIELD_KO.get(str(loc[0]), "요청 형식") if loc and e["type"] != "extra_forbidden" else "요청 형식"
        if name not in names:
            names.append(name)
        if e["type"] == HINT_ERROR and e["msg"] not in notes:
            notes.append(e["msg"])
    hint = "다시 확인할 항목: " + ", ".join(names)
    return error_response(422, ErrorCode.INVALID_REQUEST, hint + (" — " + " ".join(notes) if notes else ""))


def sse(event) -> ServerSentEvent:
    return ServerSentEvent(data=event, event=event.type)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


DB_HEALTH_TTL_S = 30.0     # [제안] 결과 재사용: 가동 확인을 자주 불러도 DB에는 30초에 한 번
DB_HEALTH_TIMEOUT_S = 4.0  # 가동 확인 기본 시간 제한(10초)보다 짧게


def _db_ping(url: str) -> None:
    with db.connection(url) as conn:
        conn.execute("SET LOCAL statement_timeout = 2000")
        conn.execute("SELECT 1").fetchone()


class DbHealth:
    """DB까지 보는 가동 확인. 결과(성공·실패 모두)를 ttl_s 동안 재사용한다. 확인은 한 번에 하나만:
    확인 중에 온 호출은 스레드를 잡지 않고 직전 결과로 답한다(DB가 느릴 때 공용 스레드 풀이 차지 않게).
    단 인스턴스 첫 확인 중이면 직전 결과가 없으므로(초기값 False로 503이 나지 않게) 진행 중 확인을 함께 기다린다."""

    def __init__(self, ping, ttl_s: float = DB_HEALTH_TTL_S, timeout_s: float = DB_HEALTH_TIMEOUT_S,
                 clock=time.monotonic) -> None:
        self._ping, self.ttl_s, self.timeout_s, self._clock = ping, ttl_s, timeout_s, clock
        self._lock = threading.Lock()
        self._ok, self._until = False, float("-inf")
        self._inflight = None  # 진행 중 확인(asyncio future)

    def _check(self) -> bool:
        try:  # 잠금은 check()가 잡아 두었다
            try:
                self._ping()
                ok = True
            except Exception:  # 상세는 로그에만(응답 본문에는 없음)
                log.warning("deep health: DB 확인 실패", exc_info=True)
                ok = False
            self._ok, self._until = ok, self._clock() + self.ttl_s
            return ok
        finally:
            self._lock.release()

    async def check(self) -> bool:
        if self._clock() < self._until:
            return self._ok
        if not self._lock.acquire(blocking=False):
            if (self._until == float("-inf") and self._inflight is not None
                    and self._inflight.get_loop() is asyncio.get_running_loop()):
                fut = self._inflight  # 첫 확인 중: 아직 결과가 없으니 함께 기다린다
            else:
                return self._ok
        else:
            # 잠금을 잡은 뒤 바로(await 전에) 스레드에 넘긴다: 이 요청이 취소·시간 초과돼도 _check가 돌아 잠금을 푼다
            fut = self._inflight = asyncio.get_running_loop().run_in_executor(None, self._check)
        try:
            return await asyncio.wait_for(asyncio.shield(fut), self.timeout_s)
        except TimeoutError:
            log.warning("deep health: DB 확인 %s초 초과", self.timeout_s)
            return False


@lru_cache(maxsize=1)
def get_db_health() -> DbHealth | None:
    url = os.environ.get("DATABASE_URL", "").strip()
    return DbHealth(lambda: _db_ping(url)) if url else None


@app.get("/api/health/deep")
async def health_deep(h: DbHealth | None = Depends(get_db_health)) -> JSONResponse:
    """가동 확인(Cloud Monitoring)용: DB에 SELECT 1. 인증·IP 속도 제한 없음(캐시로 DB를 보호). 실패면 503, 상세 없음.
    DATABASE_URL이 없는 로컬은 DB를 건너뛰고 200(Cloud Run은 DATABASE_URL 없이 시작하지 않는다)."""
    if h is None:
        return JSONResponse({"ok": True, "db": "none"})
    ok = await h.check()
    return JSONResponse({"ok": ok}, status_code=200 if ok else 503)


@app.get("/api/cities")
async def cities(svc: pipeline.Services = Depends(get_services)) -> list[City]:
    rows = _selectable(await asyncio.to_thread(svc.repo.cities))
    return [City(code=c.code, name_ko=c.name_ko, bbox=c.bbox, start_points=c.start_points, country_code=c.country_code,
                 timezone=c.timezone, currency=c.currency, local_lang=c.local_lang) for c in rows]


class Refused(Exception):
    """스트림을 열기 전 거절(429·403). 본문은 스트림 안 error 이벤트와 같은 모양."""

    def __init__(self, status: int, code: ErrorCode, hint: str, cap: str | None = None) -> None:
        self.status, self.code, self.hint, self.cap = status, code, hint, cap


@app.exception_handler(Refused)
async def refused(request: Request, exc: Refused) -> JSONResponse:
    return error_response(exc.status, exc.code, exc.hint, exc.cap)


def _selectable(rows) -> list:
    """서비스 중인(활성, repo.cities) 도시 중 여행 지역 묶음(REGIONS)에 있는 것(3차 T1-2). 묶음이 없으면 파이프라인이 돌 수
    없어 DB에서 켜져 있어도 고를 수 없다. 도시 목록·요청 검사가 같은 기준을 쓴다."""
    region_cities = {c for cities in REGIONS.values() for c in cities}
    return [c for c in rows if c.code in region_cities]


async def _active_cities(svc: pipeline.Services) -> set[str]:
    """고를 수 있는 도시 코드(_selectable). 읽지 못하면 503(닫힌 쪽)."""
    try:
        return {c.code for c in _selectable(await asyncio.to_thread(svc.repo.cities))}
    except Exception:
        log.exception("도시 목록 읽기 실패")
        raise Refused(503, ErrorCode.INTERNAL, "잠시 뒤 다시 시도해 주세요") from None


def _inactive_city_hint(req: RouteRequest, active: set[str]) -> str | None:
    """요청의 도시·기준 도시·여행 지역 묶음의 도시가 모두 활성인지. 아니면 422 안내(invalid_request와 같은 모양)."""
    if req.city not in active:
        return "다시 확인할 항목: 도시 — 아직 고를 수 없는 도시예요"
    if req.base_city != "auto" and req.base_city not in active:
        return "다시 확인할 항목: 기준 도시 — 아직 고를 수 없는 도시예요"
    if any(c not in active for r in req.trip_regions() for c in REGIONS[r]):
        return "다시 확인할 항목: 여행 지역 — 아직 고를 수 없는 지역이 있어요"
    return None


@lru_cache(maxsize=1)
def get_guard() -> guard.Guard:
    return guard.build_guard(os.environ)


get_guard()  # Cloud Run에서 TURNSTILE_SECRET이 비면 서버 시작에서 멈춘다


@app.get("/api/places/search", responses={422: {}, 429: {}, 503: {}})
async def places_search(request: Request, q: str = Query(min_length=1, max_length=PLACE_QUERY_MAX),
                        city: str = Query(default="osaka", pattern=CITY_CODE_PATTERN),
                        limit: int = Query(default=8, ge=1, le=10),
                        svc: pipeline.Services = Depends(get_services),
                        g: guard.Guard = Depends(get_guard)) -> list[PlaceSearchItem]:
    """P4 꼭 갈 곳 고르기: 우리 장소(활성·위치 있음)를 이름(한글·현지어)·구역 부분 일치로 찾는다(recommend.search_places).
    읽기만 하고 구글·Claude·임베딩을 부르지 않는다. IP 속도 제한은 별도 키(search:ip:…, 시간당 search_ip_cap), Turnstile 없음.
    3차 T1-2: 서비스 중인(활성) 도시가 아니면 422(속도 제한 몫을 쓰기 전에)."""
    if city not in await _active_cities(svc):
        raise Refused(422, ErrorCode.INVALID_REQUEST, "다시 확인할 항목: 도시 — 아직 고를 수 없는 도시예요")
    key = "search:" + guard.ip_key(_request_ip(request), g.ip_hash_key)
    try:
        allowed = await asyncio.to_thread(g.limiter.take, key, guard.hour_start(datetime.now(timezone.utc)), 1,
                                          g.search_ip_cap)
    except Exception:  # 카운터를 못 세면 받지 않는다(닫힌 쪽)
        log.exception("카운터 실패(%s)", "search:ip")
        raise Refused(503, ErrorCode.INTERNAL, "잠시 뒤 다시 시도해 주세요") from None
    if not allowed:
        raise Refused(429, ErrorCode.RATE_LIMITED, "검색이 너무 잦습니다. 잠시 뒤 다시 시도해 주세요")
    try:
        rows = await asyncio.to_thread(svc.repo.places, city)
    except Exception:
        log.exception("장소 검색: 장소 읽기 실패")
        raise Refused(503, ErrorCode.INTERNAL, "잠시 뒤 다시 시도해 주세요") from None
    return [PlaceSearchItem(id=r.id, name_ko=r.name_ko, name_local=r.name_local, theme=r.theme, area=r.area)
            for r in recommend.search_places(rows, q, limit)]


GOOGLE_CAP_HINT = "지도 서비스의 하루 사용량을 다 썼습니다. 한국 시간 오후 4~5시(미국 서부 자정)에 다시 열립니다"


@dataclass
class Admission:
    req: RouteRequest
    rec_day: datetime
    google_day: datetime
    rec: int = 0       # global:rec에 잡은 수
    routes: int = 0    # google:routes에 미리 잡은 최악 값


def _give_back_one(g: guard.Guard, key: str, day: datetime, n: int) -> None:
    if n > 0:
        try:
            g.limiter.give_back(key, day, n)
        except Exception:
            log.warning("카운터 돌려주기 실패(%s)", key, exc_info=True)


def _give_back_all(g: guard.Guard, taken: dict[str, int], day: datetime) -> None:
    for key, n in taken.items():
        _give_back_one(g, key, day, n)


def _request_ip(request: Request) -> str:
    return guard.client_ip(request.headers.get("x-forwarded-for"), request.client.host if request.client else None)


def _give_back(g: guard.Guard, adm: Admission, rec_n: int, routes_n: int) -> None:
    _give_back_one(g, "global:rec", adm.rec_day, rec_n)
    _give_back_one(g, "google:routes", adm.google_day, routes_n)


async def admit(request: Request, req: RouteRequest, svc: pipeline.Services = Depends(get_services),
                g: guard.Guard = Depends(get_guard)) -> Admission:
    """스트림 열기 전 검사: IP 속도 제한(429 RATE_LIMITED) → Turnstile(403 BOT_CHECK_FAILED, X-Job-Secret이 맞으면 건너뜀) →
    서비스 일일 상한(실제 Claude일 때만, 429 DAILY_CAP) → 구글 호출 카운터(실제 구글일 때만, 429 DAILY_CAP).
    그 전에 3차 T1-2: 도시·기준 도시·여행 지역이 서비스 중인(활성) 도시가 아니면 422 INVALID_REQUEST(몫을 쓰지 않음)."""
    if hint := _inactive_city_hint(req, await _active_cities(svc)):
        raise Refused(422, ErrorCode.INVALID_REQUEST, hint)
    now = datetime.now(timezone.utc)
    ip = _request_ip(request)
    ip_key, hour = guard.ip_key(ip, g.ip_hash_key), guard.hour_start(now)
    adm = Admission(req=req, rec_day=guard.jst_day_start(now), google_day=guard.la_day_start(now))

    async def take(key, day, n, cap) -> bool:
        try:
            return await asyncio.to_thread(g.limiter.take, key, day, n, cap)
        except Exception:  # 카운터를 못 세면 열지 않는다(닫힌 쪽). 앞서 잡은 몫은 돌려준다
            log.exception("카운터 실패(%s)", key)
            await asyncio.to_thread(_give_back, g, adm, adm.rec, adm.routes)
            if key != ip_key:
                await asyncio.to_thread(_give_back_one, g, ip_key, hour, 1)
            raise Refused(503, ErrorCode.INTERNAL, "잠시 뒤 다시 시도해 주세요") from None

    if not await take(ip_key, hour, 1, g.ip_cap):
        raise Refused(429, ErrorCode.RATE_LIMITED, "요청이 너무 잦습니다. 한 시간쯤 뒤에 다시 시도해 주세요")
    if g.turnstile and not g.is_job_caller(request.headers.get("x-job-secret")) and not (req.turnstile_token and await g.turnstile.verify(req.turnstile_token, ip)):
        raise Refused(403, ErrorCode.BOT_CHECK_FAILED, "자동 요청 확인에 실패했습니다. 확인 상자를 다시 체크해 주세요")
    if svc.llm_label != "fake":
        if not await take("global:rec", adm.rec_day, 1, g.daily_rec_cap):
            raise Refused(429, ErrorCode.DAILY_CAP, "오늘 추천 횟수를 다 썼습니다. 내일(한국 시간 자정 이후) 다시 시도해 주세요",
                          cap="service")
        adm.rec = 1
    # P5: 여러 날은 요청당 도보 교체 총 상한(14)만큼 잡는다(단일 7)
    n = guard.routes_per_request(req.duration) if getattr(svc.walker, "real_calls", False) else 0
    if n and not await take("google:routes", adm.google_day, n, g.google_routes_cap):
        await asyncio.to_thread(_give_back, g, adm, adm.rec, adm.routes)
        raise Refused(429, ErrorCode.DAILY_CAP, GOOGLE_CAP_HINT, cap="google")
    adm.routes = n
    return adm


def _release_unused(g: guard.Guard, svc: pipeline.Services, adm: Admission, rec: dict) -> None:
    """끝난 요청의 rec_log 행으로 미리 잡은 몫 중 안 쓴 만큼 돌려준다. Claude를 안 불렀으면(후보 부족 등) 일일 상한도."""
    if not rec:
        return  # 결과를 모르면 잡은 그대로 둔다(넘치는 쪽보다 모자라는 쪽)
    walk = rec["meta"]["walk_calls"] if getattr(svc.walker, "real_calls", False) else 0
    _give_back(g, adm, adm.rec if rec["meta"]["llm_calls"] == 0 else 0, adm.routes - walk if adm.routes else 0)


@app.post("/api/routes", response_class=EventSourceResponse, responses={403: {}, 422: {}, 429: {}, 503: {}})
async def routes(adm: Admission = Depends(admit), svc: pipeline.Services = Depends(get_services),
                 g: guard.Guard = Depends(get_guard)) -> AsyncIterable[ServerSentEvent]:
    finished: dict = {}
    try:
        # aclosing: 연결이 끊겨도 안쪽 파이프라인을 바로 닫아 rec_log 행(finished)을 받은 뒤 정산한다
        async with contextlib.aclosing(pipeline.run_route(adm.req, svc, on_finish=finished.update)) as events:
            async for event in events:
                yield sse(event)
    finally:
        # 이 생성기가 취소돼도 돌려주기는 끝까지 한다(pipeline의 rec_log 저장과 같은 방식)
        task = asyncio.create_task(asyncio.to_thread(_release_unused, g, svc, adm, finished))
        try:
            await asyncio.shield(task)
        except asyncio.CancelledError:
            pass
        except Exception:
            log.exception("카운터 정산 실패 rec %s", finished.get("id"))


@app.post("/api/routes/replace", responses={404: {}, 409: {}, 422: {}, 429: {}, 503: {}})
async def replace_route(request: Request, req: ReplaceRequest, svc: pipeline.Services = Depends(get_services),
                        g: guard.Guard = Depends(get_guard)) -> ReplaceResponse:
    with logs.request_scope(str(req.rec_id)):  # L2: 바꾸기 로그에도 rec_id
        return await _replace_route(request, req, svc, g)


async def _replace_route(request: Request, req: ReplaceRequest, svc: pipeline.Services,
                         g: guard.Guard) -> ReplaceResponse:
    """R2b: 한 장소 바꾸기(JSON). Claude를 부르지 않아 일일 추천 상한(global:rec)에 세지 않는다.
    IP 속도 제한은 별도 키(replace:ip:…, 시간당 replace_ip_cap) → rec_id 확인(없으면 404) → 구글 카운터(실제 구글일 때만,
    최악 값을 잡고 끝나면 안 쓴 만큼 돌려줌). Turnstile은 건너뛴다: 서버가 만든 rec_id(24시간 안·done)가 있어야만 쓸 수 있고,
    구글 호출(Routes 도보)은 카운터가 막는다([제안]). 영업 확인은 하지 않는다(D-068: Places 호출 0)."""
    now = datetime.now(timezone.utc)
    ip = _request_ip(request)
    ip_key, hour, day = "replace:" + guard.ip_key(ip, g.ip_hash_key), guard.hour_start(now), guard.la_day_start(now)
    taken = {"google:routes": 0}

    async def take(key, window, n, cap) -> bool:
        try:
            return await asyncio.to_thread(g.limiter.take, key, window, n, cap)
        except Exception:  # 카운터를 못 세면 열지 않는다(닫힌 쪽)
            log.exception("카운터 실패(%s)", key)
            await asyncio.to_thread(_give_back_all, g, taken, day)
            if key != ip_key:  # admit()과 같게: 서버 쪽 실패로 사용자의 시간당 몫을 쓰지 않는다
                await asyncio.to_thread(_give_back_one, g, ip_key, hour, 1)
            raise Refused(503, ErrorCode.INTERNAL, "잠시 뒤 다시 시도해 주세요") from None

    if not await take(ip_key, hour, 1, g.replace_ip_cap):
        raise Refused(429, ErrorCode.RATE_LIMITED, "요청이 너무 잦습니다. 한 시간쯤 뒤에 다시 시도해 주세요")
    try:
        rec = await asyncio.to_thread(svc.repo.get_rec_log, str(req.rec_id))
    except Exception:
        log.exception("rec_log 읽기 실패")
        raise Refused(503, ErrorCode.INTERNAL, "잠시 뒤 다시 시도해 주세요") from None
    if rec is None:
        raise Refused(404, ErrorCode.REC_NOT_FOUND, "이 추천은 더 바꿀 수 없습니다(24시간이 지났거나 없음). 다시 추천을 받아 주세요")
    n = guard.ROUTES_PER_REQUEST if getattr(svc.walker, "real_calls", False) else 0
    if n and not await take("google:routes", day, n, g.google_routes_cap):
        raise Refused(429, ErrorCode.DAILY_CAP, GOOGLE_CAP_HINT, cap="google")
    taken["google:routes"] = n
    usage = {"routes": 0}
    try:
        return await replace.replace_place(req, rec, svc, usage)
    except replace.StaleRec:
        log.warning("바꾸기: rec %s의 루트 장소가 지금 데이터에 없음", req.rec_id)
        raise Refused(404, ErrorCode.REC_NOT_FOUND, "장소 정보가 바뀌어 이 추천은 더 바꿀 수 없습니다. 다시 추천을 받아 주세요") from None
    except replace.BadDay:
        raise Refused(422, ErrorCode.INVALID_REQUEST, "다시 확인할 항목: 바꿀 날") from None
    except replace.BadCustom:
        raise Refused(422, ErrorCode.INVALID_REQUEST, "다시 확인할 항목: 꼭 갈 곳") from None
    except replace.BadRoute:
        raise Refused(422, ErrorCode.INVALID_REQUEST, "다시 확인할 항목: 지금 루트") from None
    except replace.NoCandidate:
        raise Refused(409, ErrorCode.NOT_ENOUGH_CANDIDATES, "같은 테마로 바꿀 곳이 더 없습니다") from None
    except Exception:
        log.exception("바꾸기 실패")
        raise Refused(500, ErrorCode.INTERNAL, "잠시 뒤 다시 시도해 주세요") from None
    finally:
        await asyncio.to_thread(_give_back_all, g, {"google:routes": taken["google:routes"] - usage["routes"]}, day)


@app.post("/api/feedback", status_code=204, responses={404: {}, 422: {}, 429: {}, 503: {}})
async def feedback(request: Request, req: FeedbackRequest, svc: pipeline.Services = Depends(get_services),
                   g: guard.Guard = Depends(get_guard)) -> Response:
    """L7: 결과 화면 의견. IP 속도 제한(별도 키 feedback:ip:…, 시간당 feedback_ip_cap) → rec 확인(없거나 done이 아니면 404,
    신고 장소가 그 rec의 후보가 아니면 422) → 저장. Turnstile은 건너뛴다(바꾸기와 같음: 서버가 만든 rec_id가 있어야 하고
    Claude·구글을 부르지 않는다). DB가 없으면 메모리(FixtureRepository)에 둔다."""
    with logs.request_scope(str(req.rec_id)):
        now = datetime.now(timezone.utc)
        ip = guard.client_ip(request.headers.get("x-forwarded-for"), request.client.host if request.client else None)
        key = "feedback:" + guard.ip_key(ip, g.ip_hash_key)
        try:
            allowed = await asyncio.to_thread(g.limiter.take, key, guard.hour_start(now), 1, g.feedback_ip_cap)
        except Exception:  # 카운터를 못 세면 받지 않는다(닫힌 쪽)
            log.exception("카운터 실패(%s)", "feedback:ip")
            raise Refused(503, ErrorCode.INTERNAL, "잠시 뒤 다시 시도해 주세요") from None
        if not allowed:
            raise Refused(429, ErrorCode.RATE_LIMITED, "의견을 너무 자주 보냈습니다. 한 시간쯤 뒤에 다시 보내 주세요")
        rec_id = str(req.rec_id)
        try:
            ids = await asyncio.to_thread(svc.repo.rec_place_ids, rec_id)
        except Exception:
            log.exception("의견: rec_log 읽기 실패")
            raise Refused(503, ErrorCode.INTERNAL, "잠시 뒤 다시 시도해 주세요") from None
        if ids is None:  # rec_log 저장이 실패·지연된 경우와 구분하려고 남긴다(rec_id는 request_scope가 붙임)
            log.warning("의견: rec 없음 또는 done 아님")
            raise Refused(404, ErrorCode.REC_NOT_FOUND, "이 추천에는 의견을 남길 수 없습니다(기록이 없거나 지워짐)")
        if req.place_id is not None and req.place_id not in ids:
            raise Refused(422, ErrorCode.INVALID_REQUEST, "다시 확인할 항목: 신고할 장소")
        row = {"rec_id": rec_id, "kind": req.kind, "stars": req.stars, "place_id": req.place_id, "reason": req.reason,
               "note": req.note, "created_at": now}
        try:
            await asyncio.to_thread(svc.repo.save_feedback, row)
        except Exception:
            log.exception("의견 저장 실패")
            raise Refused(503, ErrorCode.INTERNAL, "잠시 뒤 다시 시도해 주세요") from None
        log.info("의견 저장 %s", req.kind)
        return Response(status_code=204)


CERTS_DEFAULT_TTL_S = 300   # Cache-Control이 없을 때
CERTS_MAX_TTL_S = 3600      # 구글 공개키는 바뀌기 전에 미리 게시된다 — 길어도 1시간만 재사용
TOKEN_MAX_LEN = 4096


class _CachedGetRequest:
    """google.auth 전송 요청(google.auth.transport.Request 모양)을 감싸, GET 200 응답(구글 공개키)을
    Cache-Control max-age(최대 1시간) 동안 재사용한다. 실패 응답·GET 아닌 요청은 캐시하지 않는다."""

    def __init__(self, inner, clock=time.monotonic) -> None:
        self._inner, self._clock = inner, clock
        self._cache: dict[str, tuple[float, object]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _ttl(headers) -> float:
        cc = {k.lower(): v for k, v in dict(headers or {}).items()}.get("cache-control", "")
        m = re.search(r"max-age=(\d+)", cc)
        return min(float(m.group(1)), CERTS_MAX_TTL_S) if m else CERTS_DEFAULT_TTL_S

    def __call__(self, url, method="GET", body=None, headers=None, timeout=None, **kwargs):
        if method != "GET":
            return self._inner(url, method=method, body=body, headers=headers, timeout=timeout, **kwargs)
        with self._lock:
            hit = self._cache.get(url)
            if hit and hit[0] > self._clock():
                return hit[1]
        resp = self._inner(url, method="GET", headers=headers, timeout=timeout, **kwargs)
        if resp.status == 200:
            with self._lock:
                self._cache[url] = (self._clock() + self._ttl(resp.headers), resp)
        return resp


@lru_cache(maxsize=1)
def _certs_request() -> _CachedGetRequest:
    from google.auth.transport import requests as google_requests

    return _CachedGetRequest(google_requests.Request())


def _verify_id_token(token: str, audience: str) -> dict:
    """구글이 서명한 ID 토큰(OIDC)을 검증해 클레임을 돌려준다. 실패하면 ValueError 등.
    JWT 모양(점 3조각, 길이 상한)이 아니면 공개키를 받기 전에 거절한다. 공개키는 프로세스에서 캐시한다."""
    parts = token.split(".")
    if len(token) > TOKEN_MAX_LEN or len(parts) != 3 or not all(parts):
        raise ValueError("not a JWT")
    from google.oauth2 import id_token

    return id_token.verify_oauth2_token(token, _certs_request(), audience)


def require_job_secret(x_job_secret: str = Header(default=""), authorization: str = Header(default="")) -> None:
    """매일 작업 인증. ① Cloud Scheduler OIDC 토큰(JOB_OIDC_AUDIENCE·JOB_INVOKER_EMAIL이 둘 다 있을 때만,
    서명·audience·서비스 계정 이메일 확인) 또는 ② 공유 비밀 헤더 X-Job-Secret(수동 실행·확인용).
    설정이 비면 그 방식은 꺼진다(닫힌 쪽으로)."""
    secret = os.environ.get("JOB_SECRET", "").strip()  # build_guard와 같은 값
    if secret and x_job_secret and hmac.compare_digest(x_job_secret.encode(), secret.encode()):
        return
    audience = os.environ.get("JOB_OIDC_AUDIENCE", "").strip()
    invoker = os.environ.get("JOB_INVOKER_EMAIL", "").strip()
    scheme, _, token = authorization.partition(" ")
    if audience and invoker and scheme.lower() == "bearer" and token:
        try:
            claims = _verify_id_token(token, audience)
        except Exception as e:  # 토큰 내용은 남기지 않고 종류만
            log.warning("매일 작업: OIDC 토큰 검증 실패 (%s)", type(e).__name__)
            claims = {}
        if claims.get("email") == invoker and claims.get("email_verified") is True:
            return
    raise HTTPException(401, "unauthorized")


@lru_cache(maxsize=1)
def get_job_deps() -> tuple[jobs.JobStore, jobs.Locator | None, GooglePlaceStatus | None]:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise HTTPException(503, "DATABASE_URL이 없어 매일 작업을 할 수 없습니다")
    live = os.environ.get("GOOGLE_MODE", "fake") == "live"
    if not live:
        return jobs.DbJobStore(url), None, None
    key = os.environ["GOOGLE_MAPS_SERVER_KEY"]
    return jobs.DbJobStore(url), jobs.GoogleLocator(key), GooglePlaceStatus(key)  # D-068 신고 장소 영업 확인


@app.post("/internal/jobs/daily", dependencies=[Depends(require_job_secret)], include_in_schema=False)
async def daily_job(deps=Depends(get_job_deps), g: guard.Guard = Depends(get_guard)) -> JSONResponse:
    """구글 재조회 오류·재조회 못 해 지운 30일 초과 행·남은 캐시 없는 활성 장소가 있으면 502:
    저장·삭제는 끝냈지만 Cloud Scheduler가 실패로 기록하게 한다(jobs.needs_attention)."""
    store, locator, checker = deps
    try:
        result = await jobs.run_daily(store, locator, g.limiter, place_cap=g.google_place_cap, checker=checker)
    except Exception:  # 로그 기반 알림이 같은 키(daily_job_failed)로 잡게 여기서 남기고 500
        log.exception("daily_job_failed 매일 작업 예외로 중단")
        return JSONResponse({"error": "internal"}, status_code=500)
    if jobs.needs_attention(result):
        log.error("daily_job_failed 매일 작업: 구글 위치 캐시 확인 필요 %s", result)
        return JSONResponse(result, status_code=502)
    if result.get("status_review"):  # 200이어도 사람이 볼 장소(구글 404·id 없음·모르는 값)는 로그에 남긴다
        log.warning("daily_job_review 영업 확인 사람 확인 필요 %s", result["status_review"])
    return JSONResponse(result)
