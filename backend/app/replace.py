"""R2b POST /api/routes/replace: 루트의 한 장소를 그 rec의 후보 중 같은 테마·안 쓴 곳으로 바꾼다.

- 후보: rec_log.candidate_ids ∩ 같은 필터(정본 1번: 휴무·예산·거리, 이미 본 장소 제외) ∩ 바꿀 장소와 같은 테마,
  지금 루트(kept_ids)·exclude_ids에 없는 곳. seed 무작위 순서로 하나씩 본다.
- 시간창에 빼는 곳 없이 들어가는 후보만(추정 이동시간, routing.fits) → 영업 확인(CLOSED_*면 다음, 최대
  guard.PLACE_PER_REPLACE곳, 확인 실패는 통과 — 정본 5번과 같음) → 순서·구간·타임라인 다시 계산(routing.plan).
- Claude를 부르지 않는다. 소개는 템플릿(A-5: AI 소개가 없으면 템플릿). 체류 시간은 rec 결과의 값, 없으면 기본값.
- rec_log에 새 행을 쓰지 않는다(스키마 그대로). 구글 호출 수는 usage로 알려 main이 카운터를 정산한다.
"""
import asyncio
import logging
import random
from datetime import date

from app import guard, recommend, routing
from app.contract import ReplaceRequest, ReplaceResponse, RouteEvent, RouteRequest
from app.pipeline import Pick, Services, _intro, _place_event
from app.status import CLOSED

log = logging.getLogger(__name__)


class NoCandidate(Exception):
    pass


class BadRoute(Exception):
    """kept_ids가 그 rec의 후보가 아님(요청 오류, 422)."""


class StaleRec(Exception):
    """그 rec 이후 데이터가 바뀌어 루트 장소가 없어짐(서버 쪽 변화, 404 — 다시 추천으로 안내)."""


def _conditions(c: dict) -> RouteRequest:
    """rec_log.conditions → RouteRequest. 24시간 사이에 trip_date가 오늘보다 앞이 될 수 있어 검증 없이 만든다."""
    return RouteRequest.model_construct(**{**c, "trip_date": date.fromisoformat(c["trip_date"])})


async def replace_place(req: ReplaceRequest, rec: dict, svc: Services, usage: dict) -> ReplaceResponse:
    """usage["place"]·usage["routes"]: 실제로 나간(나갈) 구글 호출 수. 호출 전에 올린다(도중에 끊겨도 정산이 맞게)."""
    cond = _conditions(rec["conditions"])
    candidate_ids = set(rec["candidate_ids"] or [])
    if not set(req.kept_ids) <= candidate_ids:
        raise BadRoute("kept_ids must be candidates of the rec")
    city = next((c for c in await asyncio.to_thread(svc.repo.cities) if c.code == cond.city), None)
    rows = {r.id: r for r in await asyncio.to_thread(svc.repo.places, cond.city)}
    if city is None or not set(req.kept_ids) <= rows.keys():
        raise StaleRec("route places are no longer available")
    stations = await asyncio.to_thread(svc.repo.stations, cond.city)

    stays = {p["id"]: p["stay_min"] for p in (rec.get("result") or {}).get("picks", [])}

    def stop(row):
        return row, stays.get(row.id) or recommend.stay_minutes(row, None)

    theme = rows[req.replace_id].theme
    blocked = set(req.kept_ids) | set(req.exclude_ids)
    pool = [r for r in recommend.filter_places(list(rows.values()), cond, city)
            if r.id in candidate_ids and r.theme == theme and r.id not in blocked]
    random.Random(random.SystemRandom().randrange(2**31)).shuffle(pool)

    start = city.start_points[cond.start_point]
    kept = [stop(rows[i]) for i in req.kept_ids if i != req.replace_id]
    checks = 0
    chosen = None
    for row in pool:
        if not routing.fits(start, [*kept, stop(row)], cond.duration, stations):
            continue
        if row.google_place_id:
            if checks >= guard.PLACE_PER_REPLACE:
                break
            checks += 1
            if getattr(svc.status, "real_calls", False):
                usage["place"] += 1
            try:
                async with asyncio.timeout(svc.settings.status_timeout_s):
                    status = await svc.status.check(row.google_place_id)
            except Exception:
                log.warning("businessStatus 확인 실패(바꾸기) — 통과", exc_info=True)
                status = ""
            if status in CLOSED:
                continue
        chosen = stop(row)
        break
    if chosen is None:
        raise NoCandidate(theme)

    def walk_calls_out(n: int) -> None:
        if getattr(svc.walker, "real_calls", False):
            usage["routes"] = n

    stops = [*kept, chosen]
    plan = await routing.plan(start, stops, cond.start_time, cond.duration, svc.walker,
                              walk_timeout_s=svc.settings.walk_timeout_s, on_walk_calls=walk_calls_out,
                              stations=stations)
    pick = Pick(chosen[0], chosen[1], None)
    return ReplaceResponse(rec_id=rec["id"], replaced_id=req.replace_id, place=_place_event(pick), intro=_intro(pick),
                           route=RouteEvent(order=plan.order, legs=plan.legs, timeline=plan.timeline))
