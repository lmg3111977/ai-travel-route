import asyncio
import logging
import os
from collections.abc import AsyncIterable
from functools import lru_cache

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent

from app import llm, pipeline, routing
from app.contract import City, ErrorCode, ErrorEvent, RouteRequest, jst_today
from app.repo import FIXTURE_PATH, DbRepository, FixtureRepository
from app.status import FakeStatusChecker, GooglePlaceStatus

DEFAULT_DAILY_REC_CAP = 15
PIPELINE_MODEL = "haiku"  # D-041

logging.basicConfig(level=logging.INFO)


def parse_origins(raw: str) -> list[str]:
    return [o.strip() for o in raw.split(",") if o.strip()]


def allowed_origins(env) -> list[str]:
    """Cloud Run(K_SERVICE가 있음)에서 ALLOWED_ORIGINS를 빠뜨리면 조용히 localhost로 바뀌지 않게 시작을 막는다."""
    raw = env.get("ALLOWED_ORIGINS", "")
    if not raw and env.get("K_SERVICE"):
        raise RuntimeError("ALLOWED_ORIGINS must be set on Cloud Run")
    return parse_origins(raw or "http://localhost:5173")


def build_services(env) -> pipeline.Services:
    """DATABASE_URL이 있으면 DB, 없으면 fixture(손으로 만든 36곳). LLM_MODE·GOOGLE_MODE(businessStatus·Routes 도보)는 기본 fake."""
    repo = DbRepository(env["DATABASE_URL"]) if env.get("DATABASE_URL") else FixtureRepository(FIXTURE_PATH)
    model = llm.MODELS[PIPELINE_MODEL]
    mode = env.get("LLM_MODE", "fake")
    if mode == "live":
        the_llm, label = llm.AnthropicLLM(api_key=env.get("ANTHROPIC_API_KEY")), model.model_id
    else:
        the_llm, label = llm.get_llm({"LLM_MODE": mode}), "fake"
    google_mode = env.get("GOOGLE_MODE", "fake")
    if google_mode == "live":
        status = GooglePlaceStatus(env["GOOGLE_MAPS_SERVER_KEY"])
        walker = routing.GoogleWalkRouter(env["GOOGLE_MAPS_SERVER_KEY"])
    elif google_mode == "fake":
        status, walker = FakeStatusChecker(), routing.FakeWalkRouter()
    else:
        raise ValueError(f"GOOGLE_MODE must be fake or live, got {google_mode!r}")
    return pipeline.Services(repo=repo, llm=the_llm, model=model, status=status, walker=walker,
                             llm_label=label)


@lru_cache(maxsize=1)
def get_services() -> pipeline.Services:
    return build_services(os.environ)


get_services()  # 설정 오류(LLM_MODE·GOOGLE_MODE·키)면 첫 요청이 아니라 서버 시작에서 멈춘다


app = FastAPI(title="AI 여행 루트 API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins(os.environ),
    allow_methods=["GET", "POST"],
    allow_headers=["content-type"],
)


def error_response(status: int, code: ErrorCode, hint: str = "") -> JSONResponse:
    return JSONResponse(ErrorEvent(code=code, hint=hint).model_dump(mode="json"), status_code=status)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    fields = sorted({".".join(str(p) for p in e["loc"][1:]) for e in exc.errors()})
    return error_response(422, ErrorCode.INVALID_REQUEST, ", ".join(fields))


def sse(event) -> ServerSentEvent:
    return ServerSentEvent(data=event, event=event.type)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/cities")
async def cities(svc: pipeline.Services = Depends(get_services)) -> list[City]:
    rows = await asyncio.to_thread(svc.repo.cities)
    return [City(code=c.code, name_ko=c.name_ko, bbox=c.bbox, start_points=c.start_points) for c in rows]


class DailyCapExceeded(Exception):
    pass


# rec_log 저장이 계속 실패해도 상한이 열리지 않게 프로세스 안에서도 센다(JST 날짜별, DB 계산과 같은 조건)
_local_count: dict = {"day": None, "n": 0}


def _local_today() -> dict:
    today = jst_today()
    if _local_count["day"] != today:
        _local_count.update(day=today, n=0)
    return _local_count


def _count_local(rec: dict) -> None:
    if not rec["is_test"] and rec["model"] != "fake" and rec["meta"]["llm_calls"] > 0:
        _local_today()["n"] += 1


async def check_daily_cap(svc: pipeline.Services = Depends(get_services)) -> None:
    """전역 일일 상한(실제 Claude 호출만, 시험 호출 is_test는 따로 센다 A-1). 스트림을 열기 전에 검사한다.
    동시 요청이 겹치면 한두 번 넘을 수 있다 — 원자적 카운터는 S5(rate_limit)."""
    if svc.llm_label == "fake":
        return
    cap = int(os.environ.get("DAILY_REC_CAP", DEFAULT_DAILY_REC_CAP))
    if max(_local_today()["n"], await asyncio.to_thread(svc.repo.count_service_recs_today)) >= cap:
        raise DailyCapExceeded


@app.exception_handler(DailyCapExceeded)
async def daily_cap(request: Request, exc: DailyCapExceeded) -> JSONResponse:
    return error_response(429, ErrorCode.DAILY_CAP, "오늘 추천 횟수를 다 썼습니다. 내일 다시 시도해 주세요")


@app.post("/api/routes", response_class=EventSourceResponse, dependencies=[Depends(check_daily_cap)],
          responses={422: {}, 429: {}})
async def routes(req: RouteRequest, svc: pipeline.Services = Depends(get_services)) -> AsyncIterable[ServerSentEvent]:
    async for event in pipeline.run_route(req, svc, on_finish=_count_local):
        yield sse(event)
