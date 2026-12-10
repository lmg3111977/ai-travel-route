"""R2b POST /api/routes/replace: 루트의 한 장소를 그 rec의 후보 중 같은 테마·안 쓴 곳으로 바꾼다.

- 후보: rec_log.candidate_ids ∩ 같은 필터(정본 1번: 휴무·예산·거리, 이미 본 장소 제외) ∩ 바꿀 장소와 같은 테마,
  지금 루트(kept_ids)·exclude_ids에 없는 곳.
- P1: 남은 곳 + 후보 하나의 묶음마다 추천과 같은 목적식(search, rec 결과에 남긴 점수와 추정 이동시간)으로
  가장 좋은 후보와 순서를 고른다(같으면 rec 후보 순서가 앞인 곳). 점수가 없는 옛 rec은 모두 기본 점수 → 이동이 적은 곳.
  → 구간 다시 계산(routing.plan, 시각 없음 P1c).
  영업 확인은 하지 않는다(D-068: 구글 Places 호출 0, 폐업 신고 장소만 매일 작업이 확인).
- P2: 추천 때 쓴 반경·한 번 이동 상한(rec_log result.limits, 완화 포함)과 그 단계의 λ·걷기 적게를 그대로 쓴다.
  상한을 넘는 구간이 생기는 후보는 고르지 않고, 모두 넘으면 409. limits가 없는 옛 rec은 그 단계 반경·상한 없음(P2 전과 같음).
  PS: 입력 문장 단서로 바뀐 유효 범위·걷기 적게(limits.range·limits.less_walking)가 있으면 요청 조건 대신 그 값을 쓴다.
- P4: 추천 때 고른 출발점(limits.start_point 코드)을 그대로 쓰고 응답 route.start로 보낸다. 없는 옛 rec은 conditions의
  start_point, 그것도 없으면 그 도시 1순위 출발 지점(recommend.start_codes — 오사카 = 난바, 도쿄 = 신주쿠). 3차 T1-2: 도시는 rec의 city(여러 날은 그날 base_city) —
  그 도시가 이제 비활성이면(repo.cities에 없음) 404(StaleRec). 꼭 갈 곳도 사용자가 바꾸기를 누르면 바꾼다(남은 곳·출발점·상한은 그대로).
- P5 여러 날: 요청 day(필수)의 그날 조건(rec result.days[day-1]: 기준 도시·반경·상한·출발점, 그날 요일)으로, 그날 후보
  (result.days[day-1].candidates) 안에서만 고른다. 날짜마다 후보가 겹치지 않아 몇 번을 바꿔도 날짜 사이 중복 0.
  단일 rec에 day를 보내거나 여러 날 rec에 day가 없거나 범위 밖이면 422(BadDay). 단일 루트(day 없음)는 P5 전과 같다.
- D-081 지도 선택 꼭 갈 곳(pl_custom_N): rec_log에 없으므로 kept_ids에 남은 것은 요청 custom_places(이름·좌표)로 되살려
  순서·구간을 계산한다(테마 = 요청 첫 테마). 없거나 그 rec(그날) 루트에 있던 개수(result.custom)보다 많거나 도시 범위 밖이면
  422(BadCustom). 그 장소 자체를 바꾸면 같은 테마의 rec 후보로 바꾼다.
- 추천과 같은 고르기 규칙: 남은 곳(꼭 갈 곳·지도 선택 포함)과 같은 브랜드 후보는 빼고 같은 브랜드는 rec 후보 순서 앞 한 곳만
  (뺀 곳은 다른 후보가 모두 상한을 넘을 때만 고름, 바꾸는 장소의 브랜드도 미룸), 전국 체인은 동점일 때 뒤로(pool_order),
  그 rec(그날) 후보 테마가 2개 이상이면 같은 테마 연속 벌점(pipeline.SAME_THEME_PENALTY).
- Claude를 부르지 않는다. 소개는 템플릿(A-5: AI 소개가 없으면 템플릿).
- rec_log에 새 행을 쓰지 않는다(스키마 그대로). Routes 호출 수는 usage로 알려 main이 카운터를 정산한다.
"""
import asyncio
from datetime import date, timedelta

from app import recommend, routing, search
from app.contract import CUSTOM_ID_PREFIX, ReplaceRequest, ReplaceResponse, RouteEvent, RouteRequest
from app.pipeline import SAME_THEME_PENALTY, Pick, Services, _intro, _place_event, start_event


class NoCandidate(Exception):
    pass


class BadRoute(Exception):
    """kept_ids가 그 rec의 후보가 아님(요청 오류, 422)."""


class BadDay(BadRoute):
    """P5: day가 그 rec과 맞지 않음(단일 rec에 day, 여러 날 rec에 day 없음·범위 밖) — 422."""


class BadCustom(BadRoute):
    """D-081: kept_ids의 지도 선택 장소(pl_custom_*)를 custom_places로 보내지 않았거나, 그 rec(그날) 루트에 있던 개수보다
    많거나, 좌표가 도시 범위 밖 — 422."""


class StaleRec(Exception):
    """그 rec 이후 데이터가 바뀌어 루트 장소가 없어짐(서버 쪽 변화, 404 — 다시 추천으로 안내)."""


def _conditions(c: dict) -> RouteRequest:
    """rec_log.conditions → RouteRequest. 24시간 사이에 trip_date가 오늘보다 앞이 될 수 있어 검증 없이 만든다."""
    return RouteRequest.model_construct(**{**c, "trip_date": date.fromisoformat(c["trip_date"])})


async def replace_place(req: ReplaceRequest, rec: dict, svc: Services, usage: dict) -> ReplaceResponse:
    """usage["routes"]: 실제로 나간(나갈) Routes 호출 수. 호출 전에 올린다(도중에 끊겨도 정산이 맞게)."""
    cond = _conditions(rec["conditions"])
    result = rec.get("result") or {}
    day = _day_of(req, result)
    # D-081: 지도에서 고른 임시 장소는 rec_log에 없다 → 화면이 보낸 custom_places로 되살린다(그 rec 루트에 있던 개수까지)
    custom = [i for i in req.kept_ids if i.startswith(CUSTOM_ID_PREFIX)]
    refs = {c.id: c for c in req.custom_places}
    if len(custom) > (day or result).get("custom", 0) or any(i not in refs for i in custom):
        raise BadCustom("custom places in kept_ids need custom_places and must have been in the route")
    candidate_ids = set(day["candidates"] if day else rec["candidate_ids"] or [])
    if not set(req.kept_ids) - set(custom) <= candidate_ids:
        raise BadRoute("kept_ids must be candidates of the rec (of that day)")
    city_code = day["base_city"] if day else cond.city
    if day:  # 그날 요일로 휴무를 거른다
        cond = cond.model_copy(update={"trip_date": cond.trip_date + timedelta(days=day["day"] - 1)})
    city = next((c for c in await asyncio.to_thread(svc.repo.cities) if c.code == city_code), None)
    rows = {r.id: r for r in await asyncio.to_thread(svc.repo.places, city_code)}
    if city is None or not set(req.kept_ids) - set(custom) <= rows.keys():
        raise StaleRec("route places are no longer available")
    if any(not recommend.near_city(city, refs[i].lat, refs[i].lng) for i in custom):
        raise BadCustom("custom place is outside the city")
    rows |= {i: recommend.custom_row(i, refs[i], cond.themes[0]) for i in custom}  # 추천 때와 같은 테마(요청 첫 테마)
    stations = await asyncio.to_thread(svc.repo.stations, city_code)

    scores = result.get("scores") or {}
    limits = day["limits"] if day else result.get("limits")
    radius = limits["radius_m"] if limits else recommend.radius_of(cond)
    leg_cap = limits["leg_cap"] if limits else None
    # PS: 문장 단서로 컨트롤과 달라진 유효 범위·걷기 적게가 limits에 있으면 그것(없으면 요청 조건 그대로)
    stage = recommend.RANGES[(limits or {}).get("range", cond.range)]
    walk_weight, walk_cap = routing.walking((limits or {}).get("less_walking", cond.less_walking))
    code = (limits or {}).get("start_point") or rec["conditions"].get("start_point") or recommend.start_codes(city)[0]
    start = recommend.start_point(code, city, "rec")

    theme = rows[req.replace_id].theme
    blocked = set(req.kept_ids) | set(req.exclude_ids)
    pool = [r for r in recommend.filter_places(list(rows.values()), cond, start.point, radius=radius)
            if r.id in candidate_ids and r.theme == theme and r.id not in blocked]
    if not pool:
        raise NoCandidate(theme)
    rank = {pid: n for n, pid in enumerate(rec["candidate_ids"])}
    pool.sort(key=lambda r: rank[r.id])
    kept = [rows[i] for i in req.kept_ids if i != req.replace_id]
    preferred, rest = pool_order(pool, kept, rows[req.replace_id])
    choices = routing.choice_table({"start": (start.lat, start.lng)}
                                   | {r.id: (r.lat, r.lng) for r in [*kept, *pool]}, stations, walk_weight, walk_cap)
    minutes = routing.cost_table(choices, leg_cap)
    table = {r.id: {r.theme: float(scores.get(r.id, search.DEFAULT_SCORE))} for r in [*kept, *pool]}
    # 추천(route_for)과 같게 그 rec(그날) 후보의 테마가 2개 이상일 때(지도 선택 장소는 rec_log에 없어 남은 것만 더함)
    cand_themes = {rows[i].theme for i in candidate_ids if i in rows} | {rows[i].theme for i in custom}
    pen = SAME_THEME_PENALTY if len(cand_themes) >= 2 else 0.0
    best = None
    for group in (preferred, rest):  # 브랜드 중복으로 미룬 곳은 앞 묶음에 상한 안 후보가 없을 때만
        for r in group:
            ids = [*(k.id for k in kept), r.id]
            value, order = search.best_route(ids, table, minutes, k_range=(len(ids), len(ids)), lam=stage.lam,
                                             same_theme_penalty=pen)
            if search.feasible(value) and (best is None or value > best[0] + 1e-9):
                best = (value, order, r)
        if best is not None:
            break
    if best is None:  # 어느 후보로 바꿔도 한 번 이동 상한을 넘는다(P2)
        raise NoCandidate(theme)
    _, order, chosen_row = best

    def walk_calls_out(n: int) -> None:
        if getattr(svc.walker, "real_calls", False):
            usage["routes"] = n

    plan = await routing.plan(start.point, [rows[pid] for pid in order], svc.walker,
                              walk_timeout_s=svc.settings.walk_timeout_s, on_walk_calls=walk_calls_out,
                              stations=stations, walk_weight=walk_weight, walk_cap=walk_cap)
    pick = Pick(chosen_row, None)
    n = day["day"] if day else None
    route = RouteEvent(order=plan.order, legs=plan.legs, start=start_event(start), day=n,
                       region=day["region"] if day else None, base_city=city_code if day else None)
    return ReplaceResponse(rec_id=rec["id"], replaced_id=req.replace_id, place=_place_event(pick, day=n),
                           intro=_intro(pick).model_copy(update={"day": n}), route=route)


def pool_order(pool: list, kept: list, replaced=None) -> tuple[list, list]:
    """추천(select_candidates)과 같게 (먼저 볼 후보, 미룬 후보)로 나눈다. 남은 곳(꼭 갈 곳·지도 선택 포함)·바꾸는 장소와 같은
    브랜드, 그리고 같은 브랜드의 두 번째부터는 미룬 후보(버리지 않음 — 바꾸기 실패를 새로 만들지 않게). 전국 체인은 두 묶음
    모두 뒤로. pool은 rec 후보 순서(동점이면 앞이 뽑힘)."""
    keep = recommend.dedupe_brands(pool, [*kept, *([replaced] if replaced else [])])

    def chains_last(rows: list) -> list:
        return [r for r in rows if not recommend.is_chain(r)] + [r for r in rows if recommend.is_chain(r)]

    return chains_last(keep), chains_last([r for r in pool if r not in keep])


def _day_of(req: ReplaceRequest, result: dict) -> dict | None:
    """P5: 그날 기록 result.days[day-1]. 단일 rec이면 None."""
    days = result.get("days")
    if days is None:
        if req.day is not None:
            raise BadDay("day is only for multi-day recs")
        return None
    if req.day is None or not 1 <= req.day <= len(days):
        raise BadDay("multi-day recs need a day in range")
    return days[req.day - 1]
