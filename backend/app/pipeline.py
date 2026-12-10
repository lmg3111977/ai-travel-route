"""POST /api/routes 실제 파이프라인(S3, 4_설계 정본 1차 추천 규칙 1~8번).

filtering(필터) → selecting(후보 20곳 + Claude 점수 → 묶음·순서 탐색, 핀은 루트가 정해지면 한꺼번에)
→ routing(1.2km 이하 구글 도보·초과 전철 추정) → writing(소개) → done.
- P1(D-070·D-071): Claude는 후보마다 취향 점수와 상위 소개를 쓰고, 장소 수(PICK_RANGE)·묶음·순서는
  app/search.py가 점수와 추정 이동시간으로 고른다. 시간창으로 장소를 빼지 않는다(D-071 ⑩).
- Claude: 점수 검증 실패면 1회 재시도, 또 실패·예외·30초 초과면 AI 없는 대체(후보 순서로 매긴 점수로 같은 탐색, 템플릿 소개).
  점수가 들어와 루트를 정한 뒤 소개를 쓰다 끊기면 루트는 그대로, 소개만 템플릿.
- 서버 전체 마감 50초를 넘기면 error UPSTREAM_TIMEOUT. 그 밖의 예상 못 한 실패는 error INTERNAL(내부 문구는 숨김).
- 생산자 작업이 이벤트를 큐에 넣고 run_route가 마감 시간 안에서 꺼내 보낸다(마감이 yield 사이를 끊지 않게).
- rec_log에는 구글 유래 값(좌표·구간)을 넣지 않는다.
- 실시간 영업 확인(checking·businessStatus)은 D-068로 없앴다. 폐업 신고 장소만 매일 작업(app/jobs.py)이 확인한다.
- P2 이동 범위(recommend.RANGES): 단계마다 반경·한 번 이동 상한·λ, 걷기 적게는 routing.walking. 후보가 모자랄 때만
  반경 확대(recommend.widen_pool) → 상한 × LEG_CAP_RELAX → 장소 수를 MIN_PLACES까지 순으로 풀고 done.relaxed에 남긴다.
  상한을 늘리고 3곳으로도 루트가 없으면 Claude를 부르기 전에 NOT_ENOUGH_CANDIDATES. 쓴 반경·상한은 rec_log result.limits
  (바꾸기가 같은 상한을 지킨다).
- PS 입력 문장 읽기(app/note_parser.py): 후보를 고르기 전 키워드 규칙으로 범위·걷기 싫음 단서를 읽고, note가 있으면 채점 호출
  출력 맨 앞 hints(출발지·걷기 싫음)를 받는다. A안(민규 2026-12-10): 컨트롤이 기본값(range 'city'·less_walking False)일
  때만 문장 단서를 쓴다(바뀐 범위로 후보가 모자라거나 방문 수를 줄이지 않는 루트가 없으면 컨트롤 범위). 걷기 싫음은 hints가 오면 그것(루트를 정하기 전이면 구간 수단을 다시 계산), AI 없는 대체는 키워드 규칙.
  컨트롤과 달라진 유효 범위·걷기 적게는 result.limits(range·less_walking)에 남겨 바꾸기가 같은 값을 쓴다.
  meta.note_hints에는 코드·개수만 남긴다.
- D-080 반영 태그: 끝나면 applied_tags가 서버가 문장으로 실제로 바꾼 것 + hints.tags(app/note_tags.py)를 done.applied_note_tags로
  보낸다(note가 없으면 빈 목록, rec_log에는 meta.note_hints.tag_count만).
- P4 출발점(D-071 ④·D-073): 문장의 출발지 → 숙소 → near일 때 지역(recommend.note_start), 없으면 도시 출발 지점 중 조건에
  가장 맞는 곳(recommend.auto_start). 고른 출발점으로 반경·구간·탐색을 하고 route.start로 보내며, 코드를
  result.limits.start_point에 남겨 바꾸기가 같은 출발점을 쓴다(좌표는 남기지 않음).
- P4 꼭 갈 곳(D-065): 요청 must_visit(id) + 문장의 이름(이름 일치 → 메모 임베딩과 같은 모델의 유사도 MUST_SIM_MIN 이상), 합계
  최대 3곳. 필터와 상관없이 후보 맨 앞에 넣고 탐색 묶음에 반드시 포함한다(상한·방문 수를 풀어도 안 되면 상한 없이, relaxed
  leg_cap). 여행 날짜에 쉬는 곳도 빼지 않고 done.must_visit_closed로, 찾지 못한 것은 done.must_visit_unmatched로 알린다.
  rec_log에는 개수만(meta.must_visit, 이름은 남기지 않음).
- D-081 지도에서 고른 꼭 갈 곳(custom_must_visit): 요청 id 다음, 문장 이름 앞에 같은 합계 안에서. 도시 bbox ± 0.5도 밖이면
  must_visit_unmatched(이름), 같은 구글 place id(또는 50m 안 같은 이름)의 우리 장소가 있으면 그 장소, 없으면 이 요청에만 쓰는
  메모리 행 pl_custom_N(템플릿 소개). rec_log에는 pl_custom_N의 id·이름·좌표·구글 place id를 남기지 않는다
  (candidate_ids·picked_ids·result에서 빼고 개수만 result.custom·meta.must_visit.custom).
- 3차 T1-2(D-060 ⑤): 요청 도시(req.city, main이 활성 도시만 받음)의 지명 사전(note_parser.parse(note, city))·출발 지점·
  프롬프트 도시 이름(llm.system_prompt(req, 도시))을 끝까지 쓴다. 오사카면 그 전과 같다.
"""
import asyncio
import contextvars
import json
import logging
import random
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
import dataclasses
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app import embed, llm, logs, note_parser, note_tags, recommend, routing, search
from app.contract import (
    CUSTOM_ID_PREFIX, MUST_VISIT_MAX, AcceptedEvent, Attribution, DoneEvent, ErrorCode, ErrorEvent, IntroEvent, MustVisitClosed,
    PlaceEvent, RouteEvent, RouteRequest, StageEvent, StartPoint, new_rec_id,
)
from app.repo import CityInfo, PlaceRow, Repository

log = logging.getLogger(__name__)
DATA_RELEASE = "overture-2026-11-18.0"
MUST_SIM_MIN = 0.55  # [제안·조정] 꼭 갈 곳 이름 ↔ 장소 임베딩 유사도 하한(이름이 글자로 안 맞을 때만, 실제 Voyage로는 아직 안 잼)
WIKIVOYAGE_LICENSE = "CC BY-SA 4.0"
SAME_THEME_PENALTY = 0.2  # [제안] 같은 테마 연속 한 번 벌점(시내 λ 0.2 기준 이동 1분 상당), 후보 테마가 2개 이상일 때만.
# fixture 40사례(2026-12-10, 가짜 점수 두 벌): 0 → 연속 54/158·52/165구간, 총 이동 51.05·54.58분 / 0.2 → 48·45구간,
# 50.95·54.70분 / 0.4 → 40·40구간, 51.93·54.93분 → 이동 차이가 ±0.15분 안인 0.2
_pending_saves: set[asyncio.Task] = set()  # 저장 작업이 GC되지 않게 참조 보관


def _save_done(t: asyncio.Task) -> None:
    _pending_saves.discard(t)
    if not t.cancelled() and t.exception() is not None:
        log.error("rec_log 저장 실패", exc_info=t.exception())


@dataclass(frozen=True)
class Settings:
    deadline_s: float = 50
    llm_timeout_s: float = 30
    walk_timeout_s: float = routing.WALK_TIMEOUT_S


@dataclass
class Services:
    repo: Repository
    llm: object          # FakeLLM·PromptFakeLLM·AnthropicLLM (stream(model, system, user))
    model: llm.ModelConfig
    walker: routing.WalkRouter = field(default_factory=routing.FakeWalkRouter)
    settings: Settings = field(default_factory=Settings)
    llm_label: str = "fake"  # rec_log.model: 가짜면 'fake', 실제면 모델 ID
    embedder: object = field(default_factory=embed.FakeEmbedder)  # R1: FakeEmbedder·VoyageEmbedder
    embed_settings: embed.EmbedSettings = field(default_factory=embed.EmbedSettings)
    vectors: embed.VectorCache = field(default_factory=embed.VectorCache)


@dataclass
class Pick:
    row: PlaceRow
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
    relaxed: list[str] = field(default_factory=list)  # P2 푼 조건(done.relaxed)
    leg_cap: float | None = None                     # P2 실제로 쓴 한 번 이동 상한(분)
    kw_hints: note_parser.NoteHints = field(default_factory=note_parser.NoteHints)  # PS 키워드 규칙
    must_phrases: tuple[str, ...] = ()  # 소개 옮겨 적기 검사에서 뺄 꼭 갈 곳 이름 부분(P4에서 장소 사전으로)
    llm_hints: llm.LlmHints | None = None            # PS 채점 호출 hints(루트를 정할 때 쓴 것)
    less_walking: bool = False                       # PS 유효 걷기 적게(컨트롤 + 문장 단서, A안)
    range: str | None = None                         # PS 실제로 쓴 범위(문장 단서 반영, 컨트롤로 되돌렸으면 컨트롤 값)
    start: recommend.Start | None = None              # P4 고른 출발점
    must_ids: list[str] = field(default_factory=list)  # P4 꼭 갈 곳(후보·루트에 반드시)
    must_closed: list[MustVisitClosed] = field(default_factory=list)
    must_unmatched: list[str] = field(default_factory=list)
    must_meta: dict | None = None                     # rec_log.meta.must_visit(개수만)
    note_must: dict[str, str] = field(default_factory=dict)  # D-080 문장의 이름으로 찾은 꼭 갈 곳(id → name_ko)
    note_start: tuple[str, str] | None = None         # D-080 문장 출발지·숙소·near 지역이 출발점이 됐으면 (이름, source)
    applied_note_tags: list[str] = field(default_factory=list)  # D-080 done.applied_note_tags(rec_log에는 개수만)
    multi_meta: dict | None = None                    # P5 rec_log.meta.multi(일수·채점 호출 묶음·후보 수·출발점 출처)
    custom_city: dict[str, str] = field(default_factory=dict)  # D-081 임시 장소 id(pl_custom_N) → 도시 코드(rec_log에서 뺌)
    prompt_cities: list[CityInfo] = field(default_factory=list)  # 3차 T1-2 프롬프트의 여행 도시(비면 오사카)


class _Abort(Exception):
    def __init__(self, code: ErrorCode, hint: str = "") -> None:
        self.code, self.hint = code, hint


def _badges(row: PlaceRow) -> list[str]:
    return [b for b, on in (("community_pick", row.is_community_pick), ("lesser_known", row.lesser_known)) if on]


def _place_event(p: Pick, day: int | None = None) -> PlaceEvent:
    r = p.row
    return PlaceEvent(id=r.id, name_ko=r.name_ko, name_local=r.name_local, theme=r.theme, lat=r.lat, lng=r.lng,
                      badges=_badges(r), price_band=r.price_band,
                      closed_unknown=recommend.closed_unknown(r), google_place_id=r.google_place_id, day=day)


def _intro(p: Pick, note: str | None = None, exempt: Sequence[str] = ()) -> IntroEvent:
    r = p.row
    # A-5: 근거 글(위키보이지)이 있는 장소만 AI 소개를 쓰고, 나머지는 템플릿. R3: note를 옮겨 적은 소개도 템플릿
    if r.excerpt and p.ai_intro and recommend.acceptable_intro(p.ai_intro, note, exempt):
        attribution = Attribution(url=r.source_url, license=r.license or WIKIVOYAGE_LICENSE, modified=True) \
            if r.source_url else None
        return IntroEvent(id=r.id, text=p.ai_intro.strip(), basis="wikivoyage", attribution=attribution)
    return IntroEvent(id=r.id, text=recommend.template_intro(r), basis="template")


CUSTOM_PROMPT_NAME = "사용자가 고른 장소"  # D-081: 임시 지도 장소는 구글 이름 대신 이 문구만 Claude에 보낸다(규칙 11번·D-038)


def _candidate(alias: str, r: PlaceRow, must: bool = False) -> llm.Candidate:
    """must(ps-5): 꼭 갈 곳이면 발췌가 있을 때만 must_visit 표시(소개를 항상 받게). 발췌 없는 곳(지도 선택 임시 장소 포함)은
    표시하지 않는다(서버가 템플릿 소개)."""
    name = CUSTOM_PROMPT_NAME if r.id.startswith(CUSTOM_ID_PREFIX) else r.name_ko
    return llm.Candidate(alias=alias, name_ko=name, theme=r.theme, price_band=r.price_band, lesser_known=r.lesser_known,
                         excerpt=r.excerpt, must_visit=True if must and r.excerpt else None)


def _best_route(ids: list[str], table: search.Scores, costs: search.Minutes, k: tuple[int, int], lam: float,
                top_n: int, must_ids: Sequence[str], pen: float) -> tuple[float, list[str]]:
    """장소 수는 벌점 없이(조정된 α·λ 분포 그대로) 정하고, 그 루트에 같은 테마 연속이 있을 때만 같은 장소 수에서
    같은 테마 연속 벌점(pen)을 넣어 다시 고른다(연속이 없으면 그 루트가 벌점을 넣어도 최선이라 다시 돌리지 않음)."""
    value, order = search.best_route(ids, table, costs, k_range=k, lam=lam, top_n=top_n, must_ids=must_ids)
    if pen and search.feasible(value) and search.same_theme_pairs(order, table):
        n = len(order)
        value, order = search.best_route(ids, table, costs, k_range=(n, n), lam=lam, top_n=top_n, must_ids=must_ids,
                                         same_theme_penalty=pen)
    return value, order


@dataclass(frozen=True)
class Routed:
    order: list[str]
    leg_cap: float | None  # None = 상한 없음(P4 꼭 갈 곳 때문에 푼 경우)
    relaxed: list[str]  # "leg_cap"·"count"(푼 순서)


def route_for(cands: list[PlaceRow], scores: dict[str, float], choices: routing.Choices, k_range: tuple[int, int],
              stage: recommend.Range = recommend.RANGES["city"], must_ids: Sequence[str] = ()) -> Routed:
    """후보 점수(id → 0~10)로 묶음·순서를 고른다. 테마 = 장소의 카테고리(고른 카테고리마다 가장 맞는 곳을 센다).
    P2: 한 번 이동 상한 안에서. 상한 안 루트가 없으면 상한 × LEG_CAP_RELAX → 장소 수 하한 MIN_PLACES(축소 목록 →
    후보 전체 3곳) 순으로 푼다. 끝까지 없으면 NotEnoughCandidates(routable로 미리 막는다).
    P4: 묶음은 꼭 갈 곳(must_ids)을 모두 포함한다. 위 완화로도 안 되면 꼭 갈 곳을 둔 채 상한 없이(방문 수 그대로 → 안 되면
    하한 MIN_PLACES까지) 고르고 relaxed에 leg_cap(줄였으면 count도)을 남긴다(D-065: 이동 상한·방문 수를 넘쳐도 빼지 않음).
    후보 테마가 2개 이상이면 같은 테마 연속에 SAME_THEME_PENALTY(카페→카페·맛집→맛집 몰림 완화, 장소 수는 그대로 — _best_route)."""
    table = {r.id: {r.theme: float(scores.get(r.id, search.DEFAULT_SCORE))} for r in cands}
    pen = SAME_THEME_PENALTY if len({r.theme for r in cands}) >= 2 else 0.0
    ids = [r.id for r in cands]
    wide = stage.leg_cap * recommend.LEG_CAP_RELAX
    low = recommend.MIN_PLACES
    for cap, k, top_n in ((stage.leg_cap, k_range, search.TOP_N), (wide, k_range, search.TOP_N),
                          (wide, (low, k_range[1]), search.TOP_N), (wide, (low, low), len(ids))):
        value, order = _best_route(ids, table, routing.cost_table(choices, cap), k, stage.lam, top_n, must_ids, pen)
        if search.feasible(value):
            relaxed = (["leg_cap"] if cap != stage.leg_cap else []) + (["count"] if len(order) < k_range[0] else [])
            return Routed(order, cap, relaxed)
    for k in ((k_range, (low, k_range[1])) if must_ids else ()):  # 방문 수 그대로 → 안 되면 하한 MIN_PLACES
        value, order = _best_route(ids, table, routing.cost_table(choices, None), k, stage.lam, search.TOP_N, must_ids,
                                   pen)
        if search.feasible(value):
            return Routed(order, None, ["leg_cap"] + (["count"] if len(order) < k_range[0] else []))
    raise recommend.NotEnoughCandidates(len(ids))


def routable(cands: list[PlaceRow], choices: routing.Choices, stage: recommend.Range,
             must_ids: Sequence[str] = (), low: int = recommend.MIN_PLACES) -> bool:
    """점수와 상관없이 상한 안 루트가 하나라도 있는지(route_for의 마지막 시도와 같음: 늘린 상한·후보 전체·low곳,
    꼭 갈 곳은 모두 포함). 꼭 갈 곳이 있는데 없으면 _produce가 상한 없이 고른다.
    low(PS): 문장 단서 범위는 방문 수를 줄이지 않고 되는지(방문 수 하한) 본다."""
    ids = [r.id for r in cands]
    table = {i: {"x": 0.0} for i in ids}
    value, _ = search.best_route(ids, table, routing.cost_table(choices, stage.leg_cap * recommend.LEG_CAP_RELAX),
                                 k_range=(low, low), lam=stage.lam, top_n=len(ids), must_ids=must_ids)
    return search.feasible(value)


def rank_scores(cands: list[PlaceRow]) -> dict[str, float]:
    """AI 없는 대체: 후보 순서(R1 MMR·테마 할당 순)가 앞일수록 높은 점수(10 → 0)."""
    n = max(len(cands) - 1, 1)
    return {r.id: llm.SCORE_MAX * (1 - k / n) for k, r in enumerate(cands)}


@dataclass
class Scored:
    """채점 호출 결과. decided = 점수로 루트를 정함(decide를 불렀음). 아니면 호출한 쪽이 AI 없는 대체를 한다."""
    decided: bool
    intros: dict[str, str]          # 장소 id → AI 소개(형식이 맞는 것만)
    fallback_reason: str | None
    retry_reason: str | None


async def _score(svc: Services, st: _State, cands: list[PlaceRow], user: str, system: str,
                 decide: Callable[[dict[str, float]], Awaitable[None]],
                 on_hints: Callable[[llm.LlmHints], Awaitable[None]] | None, *, until: float,
                 intro_limit: int = llm.INTRO_COUNT) -> Scored:
    """Claude 채점 호출(검증 실패면 1회 재시도, 둘 다 loop 시각 until까지). 점수 배열이 닫혀 검증을 통과하면 소개를 기다리지
    않고 decide(장소 id → 점수)로 루트를 정한다. on_hints(PS): 루트를 정하기 전에 온 hints를 넘긴다(None이면 hints를 쓰지 않음).
    별칭은 후보 순서대로 c01부터(단일 루트 c01~c20, P5 여러 날 c01~c50)."""
    by_alias = {a: r for a, r in zip(llm.MULTI_ALIASES, cands)}
    aliases = list(by_alias)
    must_aliases = {a for a, r in by_alias.items() if r.id in st.must_ids}  # ps-5: 꼭 갈 곳 소개는 소개 수 밖
    intros: dict[str, str] = {}
    decided = False
    fallback: str | None = None
    retry: str | None = None

    async def attempt() -> list[str]:
        nonlocal decided
        st.llm_calls += 1
        parser = llm.ItemStreamParser("scores", "hints" if llm.wants_hints(user) else None)
        items: list[dict] = []
        errors: list[str] = ["json: 점수 배열이 닫히지 않음"]
        finished = False
        hints_seen = False
        sink: dict = {}  # 이 시도의 사용량(여러 날 채점 호출이 동시에 돌아도 LLM 인스턴스 속성처럼 섞이지 않게)

        def settle() -> None:
            # 끊긴 시도(시간 초과·공급자 오류)는 과금 토큰을 다 못 셀 수 있다 → tokens_partial로 표시하고,
            # LLM이 끊긴 데까지의 사용량을 남겼으면(partial) 그만큼은 더한다
            if not finished:
                st.tokens_partial = True
            usage, partial = ((sink["usage"], sink["partial"]) if sink else  # sink를 안 쓰는 가짜 LLM은 인스턴스 속성
                              (getattr(svc.llm, "last_usage", None), getattr(svc.llm, "last_usage_partial", False)))
            if finished or partial:
                usage = usage or {}
                for k in st.tokens:
                    st.tokens[k] += usage.get(k, 0)
            if decided:  # 끊겨도 받은 데까지의 소개는 쓴다
                try:
                    result = json.loads(parser.text)
                except ValueError:
                    result = {}
                got = llm.valid_intros(result.get("intros") if isinstance(result, dict) else None, aliases,
                                       intro_limit, must_aliases)
                intros.update({by_alias[a].id: t for a, t in got.items()})

        sink_token = llm.USAGE_SINK.set(sink)
        stream = None
        try:
            stream = svc.llm.stream(svc.model, system, user)
            async for chunk in stream:
                items += parser.feed(chunk)
                # PS: 루트를 정하기 전에 온 hints만 쓴다
                if parser.obj is not None and on_hints is not None and not hints_seen and not decided:
                    hints_seen = True
                    st.llm_hints = llm.parse_hints(parser.obj, llm.wants_cities(user))
                    await on_hints(st.llm_hints)
                if parser.closed and errors and errors[0].startswith("json:"):
                    st.invalid_aliases += sum(1 for x in items if x.get("alias") not in by_alias)
                    errors = llm.validate_scores(items, aliases)
                    if not errors:  # 점수가 다 들어오면 소개를 기다리지 않고 루트를 정한다
                        await decide({by_alias[x["alias"]].id: x["score"] for x in items})
                        decided = True
            finished = True
        finally:
            try:  # 끊긴 스트림을 여기서 닫아야 끊긴 데까지의 사용량이 sink에 남는다
                if stream is not None:
                    await stream.aclose()
            except Exception:  # 닫기 오류가 원래 오류·취소(시간 초과)를 가리지 않게 로그만
                log.exception("LLM 스트림 닫기 실패")
            finally:  # 닫다가 오류·두 번째 취소가 나도 집계·소개는 한다
                llm.USAGE_SINK.reset(sink_token)
                settle()
        return errors

    try:
        async with asyncio.timeout_at(until):
            for _ in range(2):
                try:
                    errors = await attempt()
                except Exception as e:  # 공급자 오류도 대체 결과로(정본 4번), 내용은 서버 로그에만
                    log.exception("LLM 호출 실패")
                    fallback, st.llm_error = "llm_error", type(e).__name__
                    break
                if not errors:
                    retry, fallback = fallback, None
                    break
                log.warning("LLM 응답 검증 실패: %s", errors)
                fallback = "invalid_output"
    except TimeoutError:
        fallback = "llm_timeout"
    if decided and fallback:  # 루트는 정해졌고 소개를 쓰다 끊긴 경우: 대체가 아니다(빠진 소개만 템플릿)
        retry, fallback = fallback, None
    return Scored(decided, intros, fallback, retry)


async def _select(req: RouteRequest, svc: Services, st: _State, cands: list[PlaceRow], choices: routing.Choices,
                  emit, rechoose: Callable[[bool], routing.Choices | None] | None = None,
                  control_less: bool = False, control_range: str | None = None) -> tuple[list[Pick], dict[str, float]]:
    """Claude 점수로 루트를 정해 핀을 보낸다. 실패하면 대체. (루트 순서의 장소, 후보 점수).
    req는 유효 조건(PS 키워드 단서를 반영한 범위). rechoose(걷기 적게) → 그 설정의 구간 수단(루트가 없으면 None):
    hints가 루트를 정하기 전에 오면 걷기 적게를 다시 정한다(A안: control_less가 켜져 있으면 그대로).
    control_range(PS): 문장 범위에서 방문 수를 줄여야만 루트가 되면 같은 후보·점수로 사용자가 고른 범위 단계로 다시 정하고
    st.range를 그 값으로 바꾼다(routable은 축소 목록 없이 보므로 여기서 한 번 더 막는다, 추가 호출 없음)."""
    codes = [c.code for c in st.prompt_cities] or llm.DEFAULT_CITIES
    user = llm.build_user_prompt([_candidate(a, r, r.id in st.must_ids) for a, r in zip(llm.ALIASES, cands)], req,
                                 st.start.code if st.start else None, cities=codes)
    system = llm.system_prompt(req, st.prompt_cities)
    k_range = llm.PICK_RANGE[req.duration]
    stage = recommend.RANGES[req.range]
    chosen: list[Pick] = []
    scores: dict[str, float] = {}

    async def set_less_walking(llm_less: bool | None) -> None:
        nonlocal choices
        want = note_parser.effective_less_walking(control_less, st.kw_hints.less_walking_hint, llm_less)
        if rechoose is None or want == st.less_walking:
            return
        new = await asyncio.to_thread(rechoose, want)
        if new is not None:  # 바꾼 설정으로 루트가 없으면 지금 설정 그대로
            choices, st.less_walking = new, want

    async def on_hints(h: llm.LlmHints) -> None:
        await set_less_walking(h.less_walking)

    async def decide(by_id: dict[str, float]) -> None:
        scores.update(by_id)
        rows = {r.id: r for r in cands}
        # 탐색은 순수 계산(p95 약 0.2초)이라 스레드에서: 같은 인스턴스의 다른 스트림을 멈추지 않게
        routed = await asyncio.to_thread(route_for, cands, by_id, choices, k_range, stage, st.must_ids)
        if control_range and control_range != req.range and "count" in routed.relaxed:
            # 같은 점수로, 컨트롤 단계 반경 안 후보(꼭 갈 곳은 반경과 무관)만 남겨 다시 정한다: 최종 장소·상한·반경이 한 단계 기준
            radius = recommend.radius_of(req, control_range)
            start = st.start.point
            sub = [r for r in cands if radius is None or r.id in st.must_ids
                   or recommend.distance_m(start, (r.lat, r.lng)) <= radius]
            alt = None
            if {r.theme for r in sub} == {r.theme for r in cands}:  # 반경 밖을 빼서 고른 테마가 사라지면 되돌리지 않음
                try:
                    alt = await asyncio.to_thread(route_for, sub, by_id, choices, k_range,
                                                  recommend.RANGES[control_range], st.must_ids)
                except recommend.NotEnoughCandidates:
                    pass
            # 방문 수를 지키되, 상한 있는 루트를 꼭 갈 곳 때문에 상한 없는 루트로 바꾸지는 않는다
            if alt is not None and "count" not in alt.relaxed and (alt.leg_cap is not None or routed.leg_cap is None):
                routed, st.range = alt, control_range
        st.leg_cap = routed.leg_cap
        st.relaxed += routed.relaxed
        for pid in routed.order:
            pick = Pick(rows[pid], None)
            chosen.append(pick)
            emit(_place_event(pick))

    until = asyncio.get_running_loop().time() + svc.settings.llm_timeout_s
    s = await _score(svc, st, cands, user, system, decide, on_hints, until=until)
    st.fallback_reason, st.retry_reason = s.fallback_reason, s.retry_reason
    if s.decided:
        for p in chosen:
            p.ai_intro = s.intros.get(p.row.id)
        return chosen, scores
    st.llm_hints = None  # AI 없는 대체: 걷기 싫음은 키워드 규칙만(실패한 시도의 hints는 쓰지 않는다)
    await set_less_walking(None)
    await decide(rank_scores(cands))  # 대체 결과의 소개는 템플릿(정본 4번)
    return chosen, scores


async def _produce(req: RouteRequest, svc: Services, st: _State, emit) -> None:
    if req.duration == "multi":  # P5 여러 날(app/multi.py)
        from app import multi
        return await multi.produce(req, svc, st, emit)
    emit(StageEvent(name="filtering"))
    # PS: 후보를 고르기 전 키워드 규칙. 아래 req는 유효 조건(A안: 기본값 컨트롤만 문장 단서로 바꿈), control은 사용자가 보낸 값
    control = req
    st.kw_hints = note_parser.parse(req.note, req.city)
    st.less_walking = note_parser.effective_less_walking(control.less_walking, st.kw_hints.less_walking_hint)
    city = next((c for c in await asyncio.to_thread(svc.repo.cities) if c.code == req.city), None)
    if city is None:
        raise _Abort(ErrorCode.INTERNAL, "도시 정보가 없습니다")
    st.prompt_cities = [city]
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
    note_vec = None
    if note_task:
        note_vec, st.embed_status, st.embed_tokens, st.embed_ms = await note_task
        if note_vec is None:
            log.warning("메모 임베딩 실패 %s — 메모 없이 후보를 고름", st.embed_status)

    must = await _must_visit(control, st, rows, svc, index, [city])
    # P4 출발점: 문장 단서(출발지 → 숙소 → near 지역), 없으면 조건에 가장 맞는 도시 출발 지점
    noted = recommend.note_start(st.kw_hints, control.range)
    if noted:
        st.start = recommend.start_point(noted[0], city, noted[1])
        st.note_start = (st.start.name_ko, st.start.source)
    else:
        base = req.model_copy(update={"range": note_parser.effective_range(control.range, st.kw_hints),
                                      "less_walking": st.less_walking})
        sims = {pid: embed.dot(note_vec, v) for pid, v in index.vecs.items()} if note_vec else None
        st.start = recommend.start_point(recommend.auto_start(rows, base, city, must=must, note_sims=sims), city)
    sentence_range = note_parser.effective_range(control.range, st.kw_hints, st.start.code)

    emit(StageEvent(name="selecting"))
    start = st.start.point
    stations = await asyncio.to_thread(svc.repo.stations, req.city)  # R5 전철 추정(DB 없거나 비면 fixture)
    tables: dict[bool, routing.Choices | None] = {}

    def rechoose(less_walking: bool) -> routing.Choices | None:
        """그 걷기 설정의 구간 수단, 점수와 상관없이 루트가 없으면 None(설정마다 한 번만 계산)."""
        if less_walking not in tables:
            ch = routing.choice_table(pts, stations, *routing.walking(less_walking))
            tables[less_walking] = ch if routable(cands, ch, stage, st.must_ids, low) else None
        return tables[less_walking]

    # PS: 문장 단서로 바꾼 범위에서 후보가 모자라거나(반경 확대) 방문 수를 줄이지 않는 상한 안 루트가 없으면 컨트롤 범위로
    # 다시 고른다(사용자가 고르지 않은 단계 기준의 완화 안내·오류·꼭 갈 곳 상한 해제를 내지 않게). 출발점(P4)은 그대로.
    # 범위를 바꾸지 않았으면 한 번만 돈다.
    effective_less = st.less_walking
    tries = [sentence_range, control.range] if sentence_range != control.range else [control.range]
    for n, range_code in enumerate(tries):
        last = n == len(tries) - 1
        st.less_walking = effective_less
        req = req.model_copy(update={"range": range_code, "less_walking": effective_less})
        pool, radius, widened = recommend.widen_pool(rows, req, start, st.must_ids)
        if widened and not last:
            continue
        rng = random.Random(st.seed)
        by_id = {r.id: r for r in pool}
        ranked = embed.mmr_order(list(by_id), index, note_vec, lam=svc.embed_settings.mmr_lambda, noise=svc.embed_settings.mmr_noise, rng=rng)
        try:
            cands = recommend.select_candidates([by_id[i] for i in ranked], req, rng, preordered=True, must=must)
        except recommend.NotEnoughCandidates:
            if not last:
                continue
            unexcluded = recommend.filter_places(rows, req.model_copy(update={"exclude_ids": []}), start, radius=radius)
            if req.exclude_ids and len({r.id for r in [*unexcluded, *must]}) >= recommend.MIN_CANDIDATES:  # R2a: 본 장소를 빼서 모자란 경우만
                raise _Abort(ErrorCode.NOT_ENOUGH_CANDIDATES, "이미 본 장소를 빼니 후보가 모자랍니다. 본 장소를 초기화하고 다시 추천받아 보세요")
            raise _Abort(ErrorCode.NOT_ENOUGH_CANDIDATES, "테마를 하나 더 고르거나 덜 알려진 곳 비율을 낮춰 보세요")
        pts = {"start": (start["lat"], start["lng"])} | {r.id: (r.lat, r.lng) for r in cands}
        stage = recommend.RANGES[req.range]
        low = recommend.MIN_PLACES if last else llm.PICK_RANGE[req.duration][0]
        tables.clear()
        choices = await asyncio.to_thread(rechoose, st.less_walking)
        if choices is None and st.less_walking != control.less_walking:  # 문장 단서 때문에 루트가 없으면 컨트롤 값으로
            st.less_walking = control.less_walking
            req = req.model_copy(update={"less_walking": st.less_walking})
            choices = await asyncio.to_thread(rechoose, st.less_walking)
        if choices is not None:
            break
    if choices is None and st.must_ids:  # 꼭 갈 곳: 상한 안 루트가 없어도 route_for가 상한 없이 고른다(D-065)
        choices = routing.choice_table(pts, stations, *routing.walking(st.less_walking))
    if choices is None:
        raise _Abort(ErrorCode.NOT_ENOUGH_CANDIDATES, "이동 범위를 넓히거나 테마를 하나 더 골라 보세요")
    st.candidate_ids = [r.id for r in cands]
    st.range = req.range
    if widened:
        st.relaxed.append("radius")
    chosen, scores = await _select(req, svc, st, cands, choices, emit, rechoose, control.less_walking, control.range)
    if st.range != req.range:  # 방문 수 때문에 컨트롤 범위로 다시 정했으면 범위·반경도 그 단계 값(_select가 그 반경 안 후보로 골랐다)
        req = req.model_copy(update={"range": st.range})
        radius = recommend.radius_of(req)
    if req.range != control.range and st.leg_cap is not None and st.leg_cap <= recommend.RANGES[control.range].leg_cap:
        st.relaxed = [x for x in st.relaxed if x != "leg_cap"]  # 문장 단계 상한만 늘렸고 사용자가 고른 단계 상한 안이면 안내하지 않음
    st.picked_ids = [p.row.id for p in chosen]
    walk_weight, walk_cap = routing.walking(st.less_walking)

    emit(StageEvent(name="routing"))

    def walk_calls_out(n: int) -> None:  # 호출이 나가기 전에 기록: 도중에 끊겨도 정산에서 빠지지 않게
        st.walk_calls = n
        if getattr(svc.walker, "real_calls", False):  # 가짜 Routes(A-1)는 구글 호출 수에 세지 않는다
            st.google_calls += n

    plan = await routing.plan(start, [p.row for p in chosen], svc.walker,
                              walk_timeout_s=svc.settings.walk_timeout_s, on_walk_calls=walk_calls_out,
                              stations=stations, walk_weight=walk_weight, walk_cap=walk_cap)
    st.walk_failures = plan.walk_failures
    emit(RouteEvent(order=plan.order, legs=plan.legs, start=start_event(st.start)))
    weekday = req.trip_date.isoweekday()
    st.must_closed = [MustVisitClosed(id=r.id, name_ko=r.name_ko, weekday=weekday)
                      for r in must if recommend.closed_on(r, weekday)]
    if st.must_meta is not None:
        st.must_meta["closed"] = len(st.must_closed)

    emit(StageEvent(name="writing"))
    by_id = {p.row.id: p for p in chosen}
    intros = [_intro(by_id[pid], req.note, st.must_phrases) for pid in plan.order]
    for i in intros:
        emit(i)
    # scores: R2b 바꾸기가 같은 목적식으로 고르게 남긴다(우리 장소 id → 점수, 구글 값 아님)
    st.result = {"order": plan.order, "picks": [
        {"id": pid, "badges": _badges(by_id[pid].row),
         "intro": i.model_dump(exclude={"type"})} for pid, i in zip(plan.order, intros)],
        "scores": {pid: round(v, 2) for pid, v in scores.items()},
        # P2: 바꾸기가 같은 반경·상한을 지키게(반경 None = 도시 전체)
        # P4: 고른 출발점 코드(좌표는 남기지 않음), 꼭 갈 곳 때문에 상한을 없앴으면 leg_cap None
        "limits": {"radius_m": radius, "leg_cap": st.leg_cap, "relaxed": st.relaxed, "start_point": st.start.code,
                   # PS: 문장 단서로 컨트롤과 달라졌을 때만(바꾸기가 같은 단계 λ·걷기 설정을 쓰게)
                   **({"range": req.range} if req.range != control.range else {}),
                   **({"less_walking": st.less_walking} if st.less_walking != control.less_walking else {})}}
    if req.lesser_known == "high":
        st.community_pick_ratio = sum(by_id[pid].row.is_community_pick for pid in plan.order) / len(plan.order)


def applied_tags(req: RouteRequest, st: _State) -> list[str]:
    """D-080: 서버가 문장 단서로 실제로 바꾼 것(req = 사용자가 보낸 컨트롤) + 채점 hints.tags. note가 없으면 빈 목록."""
    if not req.note:
        return []
    must_names = [name for pid, name in st.note_must.items() if pid in st.picked_ids]
    server = note_tags.server_tags(
        start=st.note_start,
        range_code=st.range if st.range != req.range else None,
        less_walking=st.less_walking and not req.less_walking,
        must_names=must_names)
    # 문장의 꼭 갈 곳 이름은 루트에 들었든, 찾았지만 빠졌든, 못 찾았든(must_visit_unmatched) AI 태그로 보이지 않게
    exclude = [*st.note_must.values(), *st.kw_hints.must_visit_names, *st.must_unmatched]
    return note_tags.merge(server, st.llm_hints.tags if st.llm_hints else (), exclude)


def start_event(s: recommend.Start) -> StartPoint:
    return StartPoint(code=s.code, name_ko=s.name_ko, lat=s.lat, lng=s.lng)


async def _must_visit(req: RouteRequest, st: _State, rows: list[PlaceRow], svc: Services,
                      index: embed.VectorIndex, cities: Sequence[CityInfo]) -> list[PlaceRow]:
    """P4 꼭 갈 곳(D-065): 요청 id(활성·위치 있는 우리 장소) → 지도에서 고른 곳(D-081) → 문장의 이름(이름 일치 → 임베딩 유사도),
    합계 MUST_VISIT_MAX곳까지. 찾지 못한 것은 st.must_unmatched(id 또는 이름), 개수는 st.must_meta. 임베딩 실패는 그 이름을
    못 찾은 것으로 둔다. D-081: 지도 선택 장소는 여행 도시(cities) 범위 밖이면 못 찾은 것(이름), 우리 장소와 같으면
    그 장소(recommend.match_custom), 아니면 메모리 전용 행 pl_custom_N(st.custom_city, rec_log에서 뺀다). 우리 장소로 못 찾은
    문장 이름이 지도에서 고른 곳의 이름과 같으면(정규화) 따로 찾지 않는다(못 찾음·임베딩 없음)."""
    # 문장의 이름은 도시 전체 장소 사전으로 다시 읽는다(이어진 이름·소개 옮겨 적기 예외는 사전에 맞을 때만, note_parser)
    places = recommend.place_names(rows)
    names = note_parser.must_visit(req.note, places)
    st.kw_hints = dataclasses.replace(st.kw_hints, must_visit_names=names)
    st.must_phrases = tuple(note_parser.must_phrases(req.note, places))
    if not req.must_visit and not names and not req.custom_must_visit:
        return []
    by_id = {r.id: r for r in rows}
    must: list[PlaceRow] = []
    for pid in req.must_visit:
        if pid in by_id:
            must.append(by_id[pid])
        else:
            st.must_unmatched.append(pid)
    from_map: set[str] = set()  # 지도에서 고른 곳(문장 꼭 갈 곳 태그에서 뺀다)
    map_names: set[str] = set()  # 그 이름(정규화): 문장에 같은 이름이 있으면 따로 찾지 않는다
    custom_db = 0
    for item in req.custom_must_visit:
        if norm := recommend.norm_name(item.name):
            map_names.add(norm)
        city = next((c for c in cities if recommend.near_city(c, item.lat, item.lng)), None)
        if city is None:
            st.must_unmatched.append(item.name)
            continue
        r = recommend.match_custom(item, rows)
        if r is not None:
            custom_db += 1
        else:
            pid = f"{CUSTOM_ID_PREFIX}{len(st.custom_city) + 1}"
            st.custom_city[pid] = city.code
            r = recommend.custom_row(pid, item, req.themes[0])
        from_map.add(r.id)
        if r not in must:
            must.append(r)
    left: list[str] = []
    for name in names:
        r = recommend.match_name(name, rows)
        if r is None:
            # 우리 장소로 못 찾은 문장 이름이 지도에서 고른 곳(도시 밖 포함)의 이름과 같으면 그곳을 적은 것(따로 찾지 않음)
            if recommend.norm_name(name) not in map_names:
                left.append(name)
        elif r not in must:
            must.append(r)
    embedded = 0
    if left and len(index) and len(must) < MUST_VISIT_MAX:
        left = left[:MUST_VISIT_MAX - len(must)]  # 남은 칸보다 많은 이름은 임베딩하지 않는다
        outs = await asyncio.gather(*(embed.embed_note(svc.embedder, n, svc.embed_settings.timeout_s) for n in left))
        embedded = len(left)
        st.embed_tokens += sum(o[2] for o in outs)  # 메모 임베딩 토큰(note_task)에 더함 — 비용 집계
        for name, (vec, status, _, _) in zip(left, outs):
            best = max(((embed.dot(vec, v), pid) for pid, v in index.vecs.items() if pid in by_id),
                       default=None) if vec else None
            if best is not None and best[0] >= MUST_SIM_MIN:
                if by_id[best[1]] not in must:
                    must.append(by_id[best[1]])
            else:
                if vec is None:
                    log.warning("꼭 갈 곳 이름 임베딩 실패 %s", status)
                st.must_unmatched.append(name)
    elif len(must) < MUST_VISIT_MAX:  # 이미 3곳이면 남은 이름은 쓰지 않는다(찾지 못한 것이 아님)
        st.must_unmatched += left
    st.must_ids = [r.id for r in must[:MUST_VISIT_MAX]]
    st.note_must = {r.id: r.name_ko for r in must[:MUST_VISIT_MAX] if r.id not in req.must_visit and r.id not in from_map}
    st.must_meta = {"requested": len(req.must_visit), "note_names": len(names), "matched": len(must),
                    "used": len(st.must_ids), "unmatched": len(st.must_unmatched), "embedded": embedded}
    if req.custom_must_visit:  # D-081: 개수만(이름·좌표·구글 place id는 남기지 않음). 없으면 meta 모양이 D-081 전과 같다
        st.must_meta |= {"custom": len(req.custom_must_visit), "custom_db": custom_db}
    return must[:MUST_VISIT_MAX]


def _hide_custom(result: dict | None, hide: set[str]) -> dict | None:
    """D-081: rec_log result에서 임시 장소(pl_custom_N)를 뺀다(순서·소개·점수·날마다 순서·후보). 바꾸기가 화면이 다시 보낸
    custom_places를 검사할 수 있게 루트에 있던 개수만 custom(여러 날은 날마다)으로 남긴다. 임시 장소가 없으면 그대로."""
    if result is None or not hide:
        return result
    out = {**result, "order": [i for i in result["order"] if i not in hide],
           "picks": [p for p in result["picks"] if p["id"] not in hide],
           "scores": {k: v for k, v in result["scores"].items() if k not in hide},
           "custom": sum(i in hide for i in result["order"])}
    if "days" in result:
        out["days"] = [{**d, "order": [i for i in d["order"] if i not in hide],
                        "candidates": [i for i in d["candidates"] if i not in hide],
                        "custom": sum(i in hide for i in d["order"])} for d in result["days"]]
    return out


async def run_route(req: RouteRequest, svc: Services, *, rec_id: str | None = None,
                    is_test: bool = False, on_finish: Callable[[dict], None] | None = None) -> AsyncIterator:
    """on_finish: rec_log 행을 저장하기 직전에 받는 콜백(main이 미리 잡은 카운터에서 안 쓴 몫을 돌려줄 때 씀)."""
    rec_id = rec_id or new_rec_id()
    started_at = datetime.now(timezone.utc)
    t0 = time.monotonic()
    st = _State(seed=req.seed if req.seed is not None else random.SystemRandom().randrange(2**31),
                less_walking=req.less_walking)
    queue: asyncio.Queue = asyncio.Queue()
    done_sentinel = object()
    first_place_ms: int | None = None
    status = "error"

    async def producer() -> None:
        try:
            await _produce(req, svc, st, queue.put_nowait)
            st.applied_note_tags = applied_tags(req, st)
            queue.put_nowait(DoneEvent(rec_id=rec_id, fallback=st.fallback_reason is not None,
                                       note_unused=bool(req.note) and st.embed_status != "ok",
                                       relaxed=st.relaxed, must_visit_closed=st.must_closed,
                                       must_visit_unmatched=st.must_unmatched, days=req.days,
                                       applied_note_tags=st.applied_note_tags))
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
        hide = set(st.custom_city)  # D-081: 임시 장소는 id·이름·좌표 모두 rec_log에 남기지 않는다(개수만)
        rec = {
            "id": rec_id, "created_at": started_at, "status": status, "is_test": is_test,
            # P5: 단일 루트는 days·regions를 남기지 않는다(조건 모양이 P5 전과 같게)
            "conditions": req.model_dump(mode="json", exclude={"turnstile_token", "seed", "exclude_ids", "note", "must_visit",
                                                               "custom_must_visit",
                                                               *(() if req.duration == "multi" else ("days", "regions"))}),
            "seed": st.seed, "candidate_ids": [i for i in st.candidate_ids if i not in hide],
            "picked_ids": [i for i in st.picked_ids if i not in hide],
            "result": _hide_custom(st.result, hide), "fallback_reason": st.fallback_reason, "model": svc.llm_label,
            "prompt_version": llm.PROMPT_VERSION, "data_release": DATA_RELEASE,
            "latency_ms": round((time.monotonic() - t0) * 1000), "first_place_ms": first_place_ms,
            "tokens": st.tokens, "google_calls": st.google_calls,
            "meta": {"llm_calls": st.llm_calls, "invalid_aliases": st.invalid_aliases,
                     "community_pick_ratio": st.community_pick_ratio, "llm_error": st.llm_error,
                     "retry_reason": st.retry_reason,
                     "walk_calls": st.walk_calls, "walk_failures": st.walk_failures,
                     "tokens_partial": st.tokens_partial,
                     "exclude_count": len(req.exclude_ids),  # 본 장소 목록 자체는 남기지 않는다(D-018)
                     "note_len": len(req.note or ""),  # R3: 자유 입력 원문은 남기지 않는다(개인정보 최소)
                     "embed_status": st.embed_status, "embed_ms": st.embed_ms, "embed_tokens": st.embed_tokens,
                     "error_code": st.error_code or (None if status == "done" else "disconnected"),
                     "start_source": st.start.source if st.start else None},
        }
        if st.multi_meta is not None:
            rec["meta"]["multi"] = st.multi_meta
        if st.must_meta is not None:  # P4: 꼭 갈 곳은 개수만(요청 id·문장 이름은 남기지 않음)
            rec["meta"]["must_visit"] = st.must_meta
        if req.note:  # PS: 단서는 코드·불린·개수만(원문·꼭 갈 곳 이름은 남기지 않음). note가 없으면 meta가 PS 전과 같다
            # 실제로 쓴 범위(st.range — 단일 루트는 컨트롤로 되돌렸으면 컨트롤 값, P5 여러 날은 multi가 문장 출발점까지 반영해 정한 값)
            applied = [k for k, on in (
                ("range", st.range is not None and st.range != req.range),
                ("less_walking", st.less_walking != req.less_walking)) if on]
            rec["meta"]["note_hints"] = {**st.kw_hints.summary(),
                                         "llm_start": st.llm_hints.start if st.llm_hints else None,
                                         "llm_less_walking": st.llm_hints.less_walking if st.llm_hints else None,
                                         "applied": applied,
                                         "tag_count": len(st.applied_note_tags)}  # D-080 태그 원문은 남기지 않음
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
