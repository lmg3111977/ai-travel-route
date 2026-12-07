"""POST /api/routes 실제 파이프라인(S3, 4_설계 정본 1차 추천 규칙 1~8번).

filtering(필터) → selecting(후보 20곳 + Claude, 핀이 고르는 대로 하나씩) → checking(businessStatus)
→ routing(순서 + 1.2km 이하 구글 도보·초과 전철 추정) → writing(소개) → done.
- Claude: 검증 실패면 1회 재시도, 또 실패·예외·30초 초과면 AI 없는 대체(테마 할당 순 상위, 템플릿 소개). 이미 보낸 핀은 유지.
- 서버 전체 마감 50초를 넘기면 error UPSTREAM_TIMEOUT. 그 밖의 예상 못 한 실패는 error INTERNAL(내부 문구는 숨김).
- 생산자 작업이 이벤트를 큐에 넣고 run_route가 마감 시간 안에서 꺼내 보낸다(마감이 yield 사이를 끊지 않게).
- rec_log에는 구글 유래 값(좌표·구간·타임라인·businessStatus)을 넣지 않는다.
"""
import asyncio
import contextvars
import json
import logging
import random
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app import embed, llm, logs, recommend, routing
from app.contract import (
    AcceptedEvent, Attribution, DoneEvent, ErrorCode, ErrorEvent, IntroEvent, PlaceEvent,
    PlaceRemovedEvent, RouteEvent, RouteRequest, StageEvent, new_rec_id,
)
from app.repo import PlaceRow, Repository
from app.status import CLOSED, StatusChecker

log = logging.getLogger(__name__)
DATA_RELEASE = "overture-2026-11-18.0"
WIKIVOYAGE_LICENSE = "CC BY-SA 4.0"
_pending_saves: set[asyncio.Task] = set()  # 저장 작업이 GC되지 않게 참조 보관


def _save_done(t: asyncio.Task) -> None:
    _pending_saves.discard(t)
    if not t.cancelled() and t.exception() is not None:
        log.error("rec_log 저장 실패", exc_info=t.exception())


@dataclass(frozen=True)
class Settings:
    deadline_s: float = 50
    llm_timeout_s: float = 30
    status_timeout_s: float = 5
    walk_timeout_s: float = routing.WALK_TIMEOUT_S


@dataclass
class Services:
    repo: Repository
    llm: object          # FakeLLM·PromptFakeLLM·AnthropicLLM (stream(model, system, user))
    model: llm.ModelConfig
    status: StatusChecker
    walker: routing.WalkRouter = field(default_factory=routing.FakeWalkRouter)
    settings: Settings = field(default_factory=Settings)
    llm_label: str = "fake"  # rec_log.model: 가짜면 'fake', 실제면 모델 ID
    embedder: object = field(default_factory=embed.FakeEmbedder)  # R1: FakeEmbedder·VoyageEmbedder
    embed_settings: embed.EmbedSettings = field(default_factory=embed.EmbedSettings)
    vectors: embed.VectorCache = field(default_factory=embed.VectorCache)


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
    status_failures: int = 0
    walk_calls: int = 0
    tokens_partial: bool = False
    walk_failures: int = 0
    community_pick_ratio: float | None = None
    llm_error: str | None = None     # 예외 종류 이름만(내용은 서버 로그)
    retry_reason: str | None = None  # 재시도로 성공했을 때 첫 시도의 실패 사유
    error_code: str | None = None
    embed_status: str | None = None  # R1: ok·no_note·no_vectors·failed_<종류>
    embed_ms: int | None = None
    embed_tokens: int = 0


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


def _intro(p: Pick, note: str | None = None) -> IntroEvent:
    r = p.row
    # A-5: 근거 글(위키보이지)이 있는 장소만 AI 소개를 쓰고, 나머지는 템플릿. R3: note를 옮겨 적은 소개도 템플릿
    if r.excerpt and p.ai_intro and recommend.acceptable_intro(p.ai_intro, note):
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
    system = llm.system_prompt(req)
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
        finished = False
        try:
            async for chunk in svc.llm.stream(svc.model, system, user):
                for item in parser.feed(chunk):
                    accept(item)
            finished = True
        finally:
            # 끊긴 시도(시간 초과·공급자 오류)는 과금 토큰을 다 못 셀 수 있다 → tokens_partial로 표시하고,
            # LLM이 끊긴 데까지의 사용량을 남겼으면(last_usage_partial) 그만큼은 더한다
            if not finished:
                st.tokens_partial = True
            if finished or getattr(svc.llm, "last_usage_partial", False):
                usage = getattr(svc.llm, "last_usage", None) or {}
                for k in st.tokens:
                    st.tokens[k] += usage.get(k, 0)
        try:
            result = json.loads(parser.text)
        except ValueError:
            return ["json: 닫히지 않은 응답"]
        if isinstance(result, dict) and isinstance(result.get("spares"), list):  # 예비의 지어낸 별칭도 센다
            st.invalid_aliases += sum(1 for a in result["spares"] if a not in by_alias)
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
                except Exception as e:  # 공급자 오류도 대체 결과로(정본 4번), 내용은 서버 로그에만
                    log.exception("LLM 호출 실패")
                    st.fallback_reason, st.llm_error = "llm_error", type(e).__name__
                    break
                if not errors:
                    st.retry_reason, st.fallback_reason = st.fallback_reason, None
                    break
                log.warning("LLM 응답 검증 실패: %s", errors)
                st.fallback_reason = "invalid_output"
    except TimeoutError:
        st.fallback_reason = "llm_timeout"

    chosen_ids = {p.row.id for p in chosen}
    if st.fallback_reason:
        for p in chosen:  # 대체 결과의 소개는 템플릿(정본 4번) — 실패한 시도의 AI 소개는 쓰지 않는다
            p.ai_intro = None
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
    if getattr(svc.status, "real_calls", False):  # 가짜 응답(A-1)은 구글 호출 수에 세지 않는다
        st.google_calls += len(targets)

    async def one(gid: str) -> str:  # 장소마다 시간 제한 → 늦은 한 곳 때문에 받은 CLOSED를 버리지 않는다
        try:
            async with asyncio.timeout(svc.settings.status_timeout_s):
                return await svc.status.check(gid)
        except Exception:
            log.warning("businessStatus 확인 실패", exc_info=True)
            st.status_failures += 1
            return ""

    results = await asyncio.gather(*(one(r.google_place_id) for r in targets))
    if targets and st.status_failures == len(targets):
        log.error("businessStatus 확인이 모두 실패(키·쿼터 확인) — 영업 확인 없이 진행")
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
    index = await svc.vectors.get(svc.repo, req.city, svc.embedder.model)
    note_task = None
    if not req.note:
        st.embed_status = "no_note"
    elif not len(index):
        st.embed_status = "no_vectors"  # 적재 전·읽기 실패: 호출해도 비교할 장소가 없다
        log.warning("장소 벡터 없음 — 메모를 후보 고르기에 쓰지 못함")
    else:  # 장소 읽기(DB)와 겹쳐서 돈다
        note_task = asyncio.create_task(embed.embed_note(svc.embedder, req.note, svc.embed_settings.timeout_s))
    try:
        rows = await asyncio.to_thread(svc.repo.places, req.city)
    except BaseException:  # 장소 읽기 실패·취소면 메모 임베딩도 멈춘다(쓰지 않을 Voyage 호출을 남기지 않게)
        if note_task:
            note_task.cancel()
        raise
    pool = recommend.filter_places(rows, req, city)
    note_vec = None
    if note_task:
        note_vec, st.embed_status, st.embed_tokens, st.embed_ms = await note_task
        if note_vec is None:
            log.warning("메모 임베딩 실패 %s — 메모 없이 후보를 고름", st.embed_status)

    emit(StageEvent(name="selecting"))
    rng = random.Random(st.seed)
    by_id = {r.id: r for r in pool}
    ranked = embed.mmr_order(list(by_id), index, note_vec, lam=svc.embed_settings.mmr_lambda, noise=svc.embed_settings.mmr_noise, rng=rng)
    try:
        cands = recommend.select_candidates([by_id[i] for i in ranked], req, rng, preordered=True)
    except recommend.NotEnoughCandidates:
        unexcluded = recommend.filter_places(rows, req.model_copy(update={"exclude_ids": []}), city)
        if req.exclude_ids and len(unexcluded) >= recommend.MIN_CANDIDATES:  # R2a: 본 장소를 빼서 모자란 경우만
            raise _Abort(ErrorCode.NOT_ENOUGH_CANDIDATES, "이미 본 장소를 빼니 후보가 모자랍니다. 본 장소를 초기화하고 다시 추천받아 보세요")
        raise _Abort(ErrorCode.NOT_ENOUGH_CANDIDATES, "테마를 하나 더 고르거나 덜 알려진 곳 비율을 낮춰 보세요")
    st.candidate_ids = [r.id for r in cands]
    chosen, spares = await _select(req, svc, st, cands, emit)

    emit(StageEvent(name="checking"))
    chosen = await _check_open(svc, st, chosen, spares, emit)
    if not chosen:
        raise _Abort(ErrorCode.NOT_ENOUGH_CANDIDATES, "영업 중인 장소가 모자랍니다")
    st.picked_ids = [p.row.id for p in chosen]

    emit(StageEvent(name="routing"))

    def walk_calls_out(n: int) -> None:  # 호출이 나가기 전에 기록: 도중에 끊겨도 정산에서 빠지지 않게
        st.walk_calls = n
        if getattr(svc.walker, "real_calls", False):  # 가짜 Routes(A-1)는 구글 호출 수에 세지 않는다
            st.google_calls += n

    stations = await asyncio.to_thread(svc.repo.stations, req.city)  # R5 전철 추정(DB 없거나 비면 fixture)
    plan = await routing.plan(city.start_points[req.start_point], [(p.row, p.stay) for p in chosen],
                              req.start_time, req.duration, svc.walker, walk_timeout_s=svc.settings.walk_timeout_s,
                              on_walk_calls=walk_calls_out, stations=stations)
    st.walk_failures = plan.walk_failures
    for pid in plan.removed:
        emit(PlaceRemovedEvent(id=pid, reason="time"))
    emit(RouteEvent(order=plan.order, legs=plan.legs, timeline=plan.timeline))

    emit(StageEvent(name="writing"))
    by_id = {p.row.id: p for p in chosen}
    intros = [_intro(by_id[pid], req.note) for pid in plan.order]
    for i in intros:
        emit(i)
    st.result = {"order": plan.order, "picks": [
        {"id": pid, "stay_min": by_id[pid].stay, "badges": _badges(by_id[pid].row),
         "intro": i.model_dump(exclude={"type"})} for pid, i in zip(plan.order, intros)]}
    if req.lesser_known == "high":
        st.community_pick_ratio = sum(by_id[pid].row.is_community_pick for pid in plan.order) / len(plan.order)


async def run_route(req: RouteRequest, svc: Services, *, rec_id: str | None = None,
                    is_test: bool = False, on_finish: Callable[[dict], None] | None = None) -> AsyncIterator:
    """on_finish: rec_log 행을 저장하기 직전에 받는 콜백(main이 미리 잡은 카운터에서 안 쓴 몫을 돌려줄 때 씀)."""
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
            queue.put_nowait(DoneEvent(rec_id=rec_id, fallback=st.fallback_reason is not None,
                                       note_unused=bool(req.note) and st.embed_status != "ok"))
        except _Abort as a:
            st.error_code = a.code.value
            if a.code == ErrorCode.INTERNAL:
                log.error("파이프라인 중단 INTERNAL: %s", a.hint)
            queue.put_nowait(ErrorEvent(code=a.code, hint=a.hint))
        except Exception:
            log.exception("파이프라인 실패")
            st.error_code = ErrorCode.INTERNAL.value
            queue.put_nowait(ErrorEvent(code=ErrorCode.INTERNAL, hint="잠시 뒤 다시 시도해 주세요"))
        finally:
            queue.put_nowait(done_sentinel)

    # L2: 이 요청의 로그에 rec_id를 싣고 note·Turnstile 토큰은 가린다(생산자·저장 작업이 이 컨텍스트에서 돈다)
    ctx = contextvars.copy_context()
    ctx.run(logs.bind_request, rec_id, (req.note, req.turnstile_token))
    yield AcceptedEvent(rec_id=rec_id)
    task = asyncio.create_task(producer(), context=ctx)
    deadline = t0 + svc.settings.deadline_s
    try:
        while True:
            try:
                ev = await asyncio.wait_for(queue.get(), max(0.0, deadline - time.monotonic()))
            except TimeoutError:
                st.error_code = ErrorCode.UPSTREAM_TIMEOUT.value
                ctx.run(log.error, "파이프라인 마감 초과 UPSTREAM_TIMEOUT (%s초)", svc.settings.deadline_s)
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
            "conditions": req.model_dump(mode="json", exclude={"turnstile_token", "seed", "exclude_ids", "note"}),
            "seed": st.seed, "candidate_ids": st.candidate_ids, "picked_ids": st.picked_ids,
            "result": st.result, "fallback_reason": st.fallback_reason, "model": svc.llm_label,
            "prompt_version": llm.PROMPT_VERSION, "data_release": DATA_RELEASE,
            "latency_ms": round((time.monotonic() - t0) * 1000), "first_place_ms": first_place_ms,
            "tokens": st.tokens, "google_calls": st.google_calls,
            "meta": {"llm_calls": st.llm_calls, "invalid_aliases": st.invalid_aliases,
                     "community_pick_ratio": st.community_pick_ratio, "llm_error": st.llm_error,
                     "retry_reason": st.retry_reason, "status_failures": st.status_failures,
                     "walk_calls": st.walk_calls, "walk_failures": st.walk_failures,
                     "tokens_partial": st.tokens_partial,
                     "exclude_count": len(req.exclude_ids),  # 본 장소 목록 자체는 남기지 않는다(D-018)
                     "note_len": len(req.note or ""),  # R3: 자유 입력 원문은 남기지 않는다(개인정보 최소)
                     "embed_status": st.embed_status, "embed_ms": st.embed_ms, "embed_tokens": st.embed_tokens,
                     "error_code": st.error_code or (None if status == "done" else "disconnected")},
        }
        if on_finish:
            on_finish(rec)
        # 저장은 따로 띄운 작업으로: 연결이 끊겨 이 생성기가 취소돼도 끝까지 하고, 실패는 콜백이 로그로 남긴다
        save = asyncio.create_task(asyncio.to_thread(svc.repo.save_rec_log, rec), context=ctx)
        _pending_saves.add(save)
        save.add_done_callback(_save_done, context=ctx)
        try:
            await asyncio.shield(save)
        except asyncio.CancelledError:
            pass
        except Exception:
            pass  # _save_done이 로그를 남긴다
