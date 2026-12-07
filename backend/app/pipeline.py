"""POST /api/routes 실제 파이프라인(S3, 4_설계 정본 1차 추천 규칙 1~8번).

filtering(필터) → selecting(후보 20곳 + Claude, 핀이 고르는 대로 하나씩) → checking(businessStatus)
→ routing(직선 추정 순서·구간) → writing(소개) → done.
- Claude: 검증 실패면 1회 재시도, 또 실패·예외·30초 초과면 AI 없는 대체(테마 할당 순 상위, 템플릿 소개). 이미 보낸 핀은 유지.
- 서버 전체 마감 50초를 넘기면 error UPSTREAM_TIMEOUT. 그 밖의 예상 못 한 실패는 error INTERNAL(내부 문구는 숨김).
- 생산자 작업이 이벤트를 큐에 넣고 run_route가 마감 시간 안에서 꺼내 보낸다(마감이 yield 사이를 끊지 않게).
- rec_log에는 구글 유래 값(좌표·구간·타임라인·businessStatus)을 넣지 않는다.
"""
import asyncio
import json
import logging
import random
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app import llm, recommend, routing
from app.contract import (
    AcceptedEvent, Attribution, DoneEvent, ErrorCode, ErrorEvent, IntroEvent, PlaceEvent,
    PlaceRemovedEvent, RouteEvent, RouteRequest, StageEvent, new_rec_id,
)
from app.repo import PlaceRow, Repository
from app.status import CLOSED, StatusChecker

log = logging.getLogger(__name__)
DATA_RELEASE = "overture-2026-11-18.0"
WIKIVOYAGE_LICENSE = "CC BY-SA 4.0"


@dataclass(frozen=True)
class Settings:
    deadline_s: float = 50
    llm_timeout_s: float = 30
    status_timeout_s: float = 5


@dataclass
class Services:
    repo: Repository
    llm: object          # FakeLLM·PromptFakeLLM·AnthropicLLM (stream(model, system, user))
    model: llm.ModelConfig
    status: StatusChecker
    settings: Settings = field(default_factory=Settings)
    llm_label: str = "fake"  # rec_log.model: 가짜면 'fake', 실제면 모델 ID


@dataclass
class Pick:
    row: PlaceRow
    stay: int
    ai_intro: str | None


@dataclass
class _State:
    seed: int
    candidate_ids: list[str] = field(default_factory=list)
    picked_ids: list[str] = field(default_factory=list)
    result: dict | None = None
    fallback_reason: str | None = None
    llm_calls: int = 0
    invalid_aliases: int = 0
    tokens: dict = field(default_factory=lambda: {"input_tokens": 0, "output_tokens": 0})
    google_calls: int = 0
    community_pick_ratio: float | None = None


class _Abort(Exception):
    def __init__(self, code: ErrorCode, hint: str = "") -> None:
        self.code, self.hint = code, hint


def _badges(row: PlaceRow) -> list[str]:
    return [b for b, on in (("community_pick", row.is_community_pick), ("lesser_known", row.lesser_known)) if on]


def _place_event(p: Pick) -> PlaceEvent:
    r = p.row
    return PlaceEvent(id=r.id, name_ko=r.name_ko, name_local=r.name_local, theme=r.theme, lat=r.lat, lng=r.lng,
                      badges=_badges(r), stay_min=p.stay, price_band=r.price_band,
                      closed_unknown=recommend.closed_unknown(r), google_place_id=r.google_place_id)


def _intro(p: Pick) -> IntroEvent:
    r = p.row
    # A-5: 근거 글(위키보이지)이 있는 장소만 AI 소개를 쓰고, 나머지는 템플릿
    if r.excerpt and p.ai_intro and recommend.acceptable_intro(p.ai_intro):
        attribution = Attribution(url=r.source_url, license=r.license or WIKIVOYAGE_LICENSE, modified=True) \
            if r.source_url else None
        return IntroEvent(id=r.id, text=p.ai_intro.strip(), basis="wikivoyage", attribution=attribution)
    return IntroEvent(id=r.id, text=recommend.template_intro(r), basis="template")


def _candidate(alias: str, r: PlaceRow) -> llm.Candidate:
    return llm.Candidate(alias=alias, name_ko=r.name_ko, theme=r.theme, price_band=r.price_band,
                         lesser_known=r.lesser_known, excerpt=r.excerpt)


async def _select(req: RouteRequest, svc: Services, st: _State, cands: list[PlaceRow], emit) -> tuple[list[Pick], list[PlaceRow]]:
    """Claude로 고르고, 실패하면 대체. (고른 곳, 예비) — 고른 곳은 이미 place로 보냈다."""
    by_alias = {a: r for a, r in zip(llm.ALIASES, cands)}
    user = llm.build_user_prompt([_candidate(a, r) for a, r in by_alias.items()], req)
    hi = llm.PICK_RANGE[req.duration][1]
    chosen: list[Pick] = []
    spare_aliases: list[str] | None = None

    def accept(item: dict) -> None:
        alias = item.get("alias")
        if alias not in by_alias:
            st.invalid_aliases += 1
            return
        row = by_alias[alias]
        if any(p.row.id == row.id for p in chosen) or len(chosen) >= hi:
            return
        pick = Pick(row, recommend.stay_minutes(row, item.get("stay_min")),
                    item.get("intro") if isinstance(item.get("intro"), str) else None)
        chosen.append(pick)
        emit(_place_event(pick))

    async def attempt() -> list[str]:
        st.llm_calls += 1
        parser = llm.PickStreamParser()
        async for chunk in svc.llm.stream(svc.model, llm.SYSTEM_PROMPT, user):
            for item in parser.feed(chunk):
                accept(item)
        usage = getattr(svc.llm, "last_usage", None) or {}
        for k in st.tokens:
            st.tokens[k] += usage.get(k, 0)
        try:
            result = json.loads(parser.text)
        except ValueError:
            return ["json: 닫히지 않은 응답"]
        errors = llm.validate_result(result, req.duration, list(by_alias))
        if not errors:
            nonlocal spare_aliases
            spare_aliases = result["spares"]
        return errors

    try:
        async with asyncio.timeout(svc.settings.llm_timeout_s):
            for _ in range(2):
                try:
                    errors = await attempt()
                except Exception:  # 공급자 오류도 대체 결과로(정본 4번), 내용은 서버 로그에만
                    log.exception("LLM 호출 실패")
                    st.fallback_reason = "llm_error"
                    break
                if not errors:
                    st.fallback_reason = None
                    break
                log.warning("LLM 응답 검증 실패: %s", errors)
                st.fallback_reason = "invalid_output"
    except TimeoutError:
        st.fallback_reason = "llm_timeout"

    chosen_ids = {p.row.id for p in chosen}
    if st.fallback_reason:
        picks, _ = recommend.fallback_picks(cands, req.duration)
        for row in picks:
            if len(chosen) >= max(len(picks), 1) or row.id in chosen_ids:
                continue
            pick = Pick(row, recommend.stay_minutes(row, None), None)
            chosen.append(pick)
            chosen_ids.add(row.id)
            emit(_place_event(pick))
        rest = [r for r in cands if r.id not in chosen_ids]
        return chosen, rest[:recommend.SPARE_COUNT]
    spares = [by_alias[a] for a in spare_aliases or [] if by_alias[a].id not in chosen_ids]
    spares += [r for r in cands if r.id not in chosen_ids and r not in spares]
    return chosen, spares[:recommend.SPARE_COUNT]


async def _check_open(svc: Services, st: _State, chosen: list[Pick], spares: list[PlaceRow], emit) -> list[Pick]:
    """선택 + 예비를 병렬로 확인. CLOSED_*만 빼고(→ 예비로 교체), 확인 실패·place_id 없음은 그대로 둔다."""
    targets = [r for r in [p.row for p in chosen] + spares if r.google_place_id]
    st.google_calls += len(targets)

    async def one(gid: str) -> str:
        try:
            return await svc.status.check(gid)
        except Exception:
            log.warning("businessStatus 확인 실패", exc_info=True)
            return ""

    try:
        async with asyncio.timeout(svc.settings.status_timeout_s):
            results = await asyncio.gather(*(one(r.google_place_id) for r in targets))
    except TimeoutError:
        log.warning("businessStatus 확인 시간 초과 — 모두 유지")
        results = [""] * len(targets)
    closed = {r.id for r, s in zip(targets, results) if s in CLOSED}
    open_spares = [r for r in spares if r.id not in closed]
    kept: list[Pick] = []
    for p in chosen:
        if p.row.id not in closed:
            kept.append(p)
            continue
        emit(PlaceRemovedEvent(id=p.row.id, reason="closed"))
        if open_spares:
            row = open_spares.pop(0)
            sub = Pick(row, recommend.stay_minutes(row, None), None)
            kept.append(sub)
            emit(_place_event(sub))
    return kept


async def _produce(req: RouteRequest, svc: Services, st: _State, emit) -> None:
    emit(StageEvent(name="filtering"))
    city = next((c for c in await asyncio.to_thread(svc.repo.cities) if c.code == req.city), None)
    if city is None:
        raise _Abort(ErrorCode.INTERNAL, "도시 정보가 없습니다")
    rows = await asyncio.to_thread(svc.repo.places, req.city)
    pool = recommend.filter_places(rows, req, city)

    emit(StageEvent(name="selecting"))
    try:
        cands = recommend.select_candidates(pool, req, random.Random(st.seed))
    except recommend.NotEnoughCandidates:
        raise _Abort(ErrorCode.NOT_ENOUGH_CANDIDATES, "테마를 하나 더 고르거나 덜 알려진 곳 비율을 낮춰 보세요")
    st.candidate_ids = [r.id for r in cands]
    chosen, spares = await _select(req, svc, st, cands, emit)

    emit(StageEvent(name="checking"))
    chosen = await _check_open(svc, st, chosen, spares, emit)
    if not chosen:
        raise _Abort(ErrorCode.NOT_ENOUGH_CANDIDATES, "영업 중인 장소가 모자랍니다")
    st.picked_ids = [p.row.id for p in chosen]

    emit(StageEvent(name="routing"))
    plan = routing.plan(city.start_points[req.start_point], [(p.row, p.stay) for p in chosen],
                        req.start_time, req.duration)
    for pid in plan.removed:
        emit(PlaceRemovedEvent(id=pid, reason="time"))
    emit(RouteEvent(order=plan.order, legs=plan.legs, timeline=plan.timeline))

    emit(StageEvent(name="writing"))
    by_id = {p.row.id: p for p in chosen}
    intros = [_intro(by_id[pid]) for pid in plan.order]
    for i in intros:
        emit(i)
    st.result = {"order": plan.order, "picks": [
        {"id": pid, "stay_min": by_id[pid].stay, "badges": _badges(by_id[pid].row),
         "intro": i.model_dump(exclude={"type"})} for pid, i in zip(plan.order, intros)]}
    if req.lesser_known == "high":
        st.community_pick_ratio = sum(by_id[pid].row.is_community_pick for pid in plan.order) / len(plan.order)


async def run_route(req: RouteRequest, svc: Services, *, rec_id: str | None = None,
                    is_test: bool = False) -> AsyncIterator:
    rec_id = rec_id or new_rec_id()
    started_at = datetime.now(timezone.utc)
    t0 = time.monotonic()
    st = _State(seed=req.seed if req.seed is not None else random.SystemRandom().randrange(2**31))
    queue: asyncio.Queue = asyncio.Queue()
    done_sentinel = object()
    first_place_ms: int | None = None
    status = "error"

    async def producer() -> None:
        try:
            await _produce(req, svc, st, queue.put_nowait)
            queue.put_nowait(DoneEvent(rec_id=rec_id, fallback=st.fallback_reason is not None))
        except _Abort as a:
            queue.put_nowait(ErrorEvent(code=a.code, hint=a.hint))
        except Exception:
            log.exception("파이프라인 실패")
            queue.put_nowait(ErrorEvent(code=ErrorCode.INTERNAL, hint="잠시 뒤 다시 시도해 주세요"))
        finally:
            queue.put_nowait(done_sentinel)

    yield AcceptedEvent(rec_id=rec_id)
    task = asyncio.create_task(producer())
    deadline = t0 + svc.settings.deadline_s
    try:
        while True:
            try:
                ev = await asyncio.wait_for(queue.get(), max(0.0, deadline - time.monotonic()))
            except TimeoutError:
                yield ErrorEvent(code=ErrorCode.UPSTREAM_TIMEOUT, hint="시간이 너무 걸렸습니다. 다시 시도해 주세요")
                break
            if ev is done_sentinel:
                break
            if ev.type == "place" and first_place_ms is None:
                first_place_ms = round((time.monotonic() - t0) * 1000)
            if ev.type == "done":
                status = "done"
            yield ev
    finally:
        task.cancel()
        rec = {
            "id": rec_id, "created_at": started_at, "status": status, "is_test": is_test,
            "conditions": req.model_dump(mode="json", exclude={"turnstile_token", "seed"}),
            "seed": st.seed, "candidate_ids": st.candidate_ids, "picked_ids": st.picked_ids,
            "result": st.result, "fallback_reason": st.fallback_reason, "model": svc.llm_label,
            "prompt_version": llm.PROMPT_VERSION, "data_release": DATA_RELEASE,
            "latency_ms": round((time.monotonic() - t0) * 1000), "first_place_ms": first_place_ms,
            "tokens": st.tokens, "google_calls": st.google_calls,
            "meta": {"llm_calls": st.llm_calls, "invalid_aliases": st.invalid_aliases,
                     "community_pick_ratio": st.community_pick_ratio},
        }
        try:  # 로그 저장 실패가 응답을 망치지 않게. 연결이 끊겨 취소돼도 저장은 끝까지(shield)
            await asyncio.shield(asyncio.to_thread(svc.repo.save_rec_log, rec))
        except (Exception, asyncio.CancelledError):
            log.exception("rec_log 저장 실패")
