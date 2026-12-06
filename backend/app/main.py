import asyncio
import os
from collections.abc import AsyncIterable

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.sse import EventSourceResponse, ServerSentEvent

from app.contract import (
    AcceptedEvent,
    DoneEvent,
    PlaceEvent,
    RouteRequest,
    StageEvent,
    new_rec_id,
)

PLACE_INTERVAL_S = 1.0  # S1a 가짜 스트림의 핀 간격


def parse_origins(raw: str) -> list[str]:
    return [o.strip() for o in raw.split(",") if o.strip()]


def allowed_origins(env) -> list[str]:
    """Cloud Run(K_SERVICE가 있음)에서 ALLOWED_ORIGINS를 빠뜨리면 조용히 localhost로 바뀌지 않게 시작을 막는다."""
    raw = env.get("ALLOWED_ORIGINS", "")
    if not raw and env.get("K_SERVICE"):
        raise RuntimeError("ALLOWED_ORIGINS must be set on Cloud Run")
    return parse_origins(raw or "http://localhost:5173")


app = FastAPI(title="AI 여행 루트 API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins(os.environ),
    allow_methods=["GET", "POST"],
    allow_headers=["content-type"],
)

# S1a 가짜 장소(좌표는 손으로 넣은 대략값, 구글 데이터 아님). S3에서 실제 파이프라인으로 바뀐다.
FAKE_PLACES = [
    PlaceEvent(id="pl_fake1", name_ko="오사카성", name_local="大阪城", theme="sight",
               lat=34.6873, lng=135.5262, badges=["community_pick"], stay_min=90),
    PlaceEvent(id="pl_fake2", name_ko="구로몬 시장", name_local="黒門市場", theme="food",
               lat=34.6654, lng=135.5066, stay_min=60, price_band=2),
    PlaceEvent(id="pl_fake3", name_ko="도톤보리", name_local="道頓堀", theme="sight",
               lat=34.6687, lng=135.5013, badges=["community_pick"], stay_min=60),
    PlaceEvent(id="pl_fake4", name_ko="나카자키초 카페 거리", name_local="中崎町", theme="cafe",
               lat=34.7069, lng=135.5052, badges=["lesser_known"], stay_min=40,
               closed_unknown=True),
    PlaceEvent(id="pl_fake5", name_ko="신세카이", name_local="新世界", theme="food",
               lat=34.6525, lng=135.5063, stay_min=60, price_band=1),
]


def sse(event) -> ServerSentEvent:
    return ServerSentEvent(data=event, event=event.type)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.post("/api/routes", response_class=EventSourceResponse)
async def routes(req: RouteRequest) -> AsyncIterable[ServerSentEvent]:
    rec_id = new_rec_id()  # S1a·S1b는 만들기만 하고 저장하지 않는다
    yield sse(AcceptedEvent(rec_id=rec_id))
    yield sse(StageEvent(name="selecting"))
    for place in FAKE_PLACES:
        await asyncio.sleep(PLACE_INTERVAL_S)
        yield sse(place)
    yield sse(DoneEvent(rec_id=rec_id))
