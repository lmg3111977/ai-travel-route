"""P5 여러 날·여러 권역(D-073, D-079). POST /api/routes에서 duration == "multi"일 때 pipeline._produce가 부른다.

- 날마다 한 묶음·한 기준 도시(D-073 ③). 묶음이 여러 개면 묶음마다 하루 이상, 남은 날은 후보가 넉넉한 묶음에(assign_regions).
  권역 사이 이동일은 계산하지 않는다.
- 묶음의 후보 풀(테마·예산·이미 본 곳)을 그 묶음의 일수만큼 좌표로 가까운 무리로 나눈다(split_days: 크기 차이 1 이하,
  seed로 결정적). 무리 하나 = 하루. 하루 후보는 그 무리 안에서만 고르므로 날짜 사이 장소 중복은 구조적으로 0이다.
- 꼭 갈 곳(P4)은 무리를 나눈 뒤 중심이 가장 가까운 날 하루에만 넣는다(그날 탐색이 반드시 포함). 휴무 안내는 그날 요일로.
- 출발점: 입력 문장의 출발지·숙소(D-079 A안, 따로 입력 칸 없음)가 있으면 그 도시의 모든 날에 같은 출발점, 없으면 날마다
  무리 중심에서 가장 가까운 지명(recommend.start_point 코드). 3차 T1-2: 문장은 도시마다 그 도시 지명 사전으로 읽는다
  (간사이+간토면 "신주쿠 숙소"는 도쿄 날에만, "난바 숙소"는 오사카 날에만, 두 도시에 다 있는 "니혼바시"는 어느 날에도 쓰지 않음). 문장 출발점에서 상한 안 루트가 없는 날(숙소에서 먼 무리)은
  그날만 자동 출발점.
- 하루 = 단일 루트의 하루(full)와 같은 규칙: 그날 출발점 반경(이동 범위)·휴무(그날 요일)·한 번 이동 상한·완화(반경 → 상한 →
  장소 수)·P1b 정확 탐색(pipeline.route_for). 날마다 5~7곳, 완화하면 3곳까지.
- Claude 채점은 일수만큼 늘리지 않는다: 모든 날 후보를 한 호출에(별칭 c01~c50), 후보가 50곳을 넘으면(6~7일) 날짜를 둘로 나눠
  2회(동시에, 같은 30초 안). 점수가 닫히면 그 호출의 날들의 루트를 한꺼번에 정해 핀을 보낸다(둘째 호출은 첫째가 정한 뒤 —
  걷기 설정이 모든 날 같게). 실패면 그 호출의 날들만 AI 없는 대체(done.fallback = 한 날이라도 대체).
- 구글 도보 교체는 요청당 총 routing.MULTI_MAX_WALK_CALLS(날마다 고르게), 넘는 도보 구간은 추정 그대로.
- rec_log result.days에 날마다 묶음·기준 도시·순서·후보·limits(반경·상한·완화·출발점)를 남겨 바꾸기(replace)가 그날 후보·조건만
  쓴다(날짜 사이 후보가 겹치지 않아 바꿔도 중복 0, 구글 유래 좌표·구간은 남기지 않음).
"""
import asyncio
import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

from app import embed, llm, note_parser, pipeline, recommend, routing
from app.contract import (
    DAY_PLACES_MAX, REGIONS, ErrorCode, MustVisitClosed, RouteEvent, RouteRequest, StageEvent,
)
from app.repo import CityInfo, PlaceRow

CANDIDATES_PER_DAY = 10   # [제안·조정] 하루 후보 수(채점·탐색). 5일 = 50곳 = 채점 1회
DAY_MIN_CANDIDATES = recommend.MIN_PLACES  # 하루 후보 하한(장소 수를 줄여도 3곳)
SPLIT_ITERS = 10          # 무리 나누기 반복 상한


@dataclass
class Day:
    day: int
    region: str
    city: CityInfo
    trip_date: date
    pool: list[PlaceRow]                                   # 그날 무리(꼭 갈 곳 제외)
    must: list[PlaceRow] = field(default_factory=list)     # 그날 넣는 꼭 갈 곳
    start: recommend.Start | None = None
    radius: int | None = None
    relaxed: list[str] = field(default_factory=list)
    cands: list[PlaceRow] = field(default_factory=list)
    leg_cap: float | None = None
    order: list[str] = field(default_factory=list)

    @property
    def must_ids(self) -> list[str]:
        return [m.id for m in self.must]

    @property
    def pts(self) -> dict[str, tuple[float, float]]:
        assert self.start is not None
        return {"start": (self.start.lat, self.start.lng)} | {r.id: (r.lat, r.lng) for r in self.cands}


def centroid(rows: Sequence[PlaceRow]) -> tuple[float, float]:
    return sum(r.lat for r in rows) / len(rows), sum(r.lng for r in rows) / len(rows)


def split_days(rows: Sequence[PlaceRow], k: int, rng: random.Random) -> list[list[PlaceRow]]:
    """rows를 좌표로 가까운 k개 무리로 나눈다(크기는 n//k 또는 n//k + 1). 시작 중심은 seed로 한 곳 + 이미 고른 중심에서
    가장 먼 곳, 그다음 크기 제한 안에서 가까운 중심에 배정 → 중심 다시 계산을 반복한다. 같은 rows·seed면 같은 결과.
    무리 순서 = 중심이 북쪽인 것부터(같으면 서쪽)."""
    pts = sorted(rows, key=lambda r: r.id)
    n = len(pts)
    if k <= 1 or n <= 1:
        return [list(pts)]
    k = min(k, n)
    first = pts[rng.randrange(n)]
    cents = [(first.lat, first.lng)]
    while len(cents) < k:
        far = max(pts, key=lambda r: (min(recommend.distance_m((r.lat, r.lng), c) for c in cents), r.id))
        cents.append((far.lat, far.lng))
    small = n // k
    groups: list[list[PlaceRow]] = []
    for _ in range(SPLIT_ITERS):
        pairs = sorted((recommend.distance_m((r.lat, r.lng), c), i, j) for i, r in enumerate(pts)
                       for j, c in enumerate(cents))
        sizes = [0] * k
        big_left = n % k  # 한 곳 더 받을 수 있는 무리 수
        where = [-1] * n
        for _, i, j in pairs:
            if where[i] >= 0:
                continue
            if sizes[j] < small or (sizes[j] == small and big_left > 0):
                if sizes[j] == small:
                    big_left -= 1
                where[i] = j
                sizes[j] += 1
        new = [[pts[i] for i in range(n) if where[i] == j] for j in range(k)]
        new_cents = [centroid(g) for g in new]
        if new == groups:
            break
        groups, cents = new, new_cents
    return sorted(groups, key=lambda g: (-centroid(g)[0], centroid(g)[1]))


def assign_regions(regions: Sequence[str], days: int, pool_sizes: dict[str, int]) -> list[str]:
    """날마다 묶음(고른 순서대로 이어서). 묶음마다 하루, 남은 날은 (후보 수 ÷ (배정 일수 + 1))가 큰 묶음(같으면 앞)."""
    counts = dict.fromkeys(regions, 1)
    for _ in range(days - len(regions)):
        best = max(regions, key=lambda r: (pool_sizes[r] / (counts[r] + 1), -regions.index(r)))
        counts[best] += 1
    return [r for r in regions for _ in range(counts[r])]


def batches(days: Sequence[Day], limit: int = len(llm.MULTI_ALIASES)) -> list[list[Day]]:
    """채점 호출 묶음: 날짜 순서대로 후보 합이 limit(별칭 수)를 넘지 않게. 하루 후보 ≤ 10(꼭 갈 곳 포함)이라 7일도 2회."""
    out: list[list[Day]] = []
    size = 0
    for d in days:
        if out and size + len(d.cands) <= limit:
            out[-1].append(d)
            size += len(d.cands)
        else:
            out.append([d])
            size = len(d.cands)
    return out


def start_codes(city: CityInfo) -> list[str]:
    """그 도시에서 출발점이 될 수 있는 지명 코드(도시 출발 지점(recommend.start_codes 결정적 순서) + 그 도시 지명 사전 대표 좌표, 사전 없는 도시는 출발 지점만)."""
    codes = recommend.start_codes(city)
    codes += [c for c in note_parser.area_coords_for(city.code) if c not in codes]
    return codes


def auto_day_start(city: CityInfo, rows: Sequence[PlaceRow]) -> str:
    """문장 출발점이 없을 때: 그날 장소 중심에서 가장 가까운 지명(같으면 목록 앞)."""
    c = centroid(rows)
    codes = start_codes(city)
    return min(codes, key=lambda code: (recommend.distance_m(recommend.start_point(code, city).point, c),
                                        codes.index(code)))


def _keep(r: PlaceRow, req: RouteRequest) -> bool:
    """묶음 후보 풀 필터(휴무·반경은 날마다): 이미 본 곳·테마·예산."""
    return (r.id not in req.exclude_ids and r.theme in req.themes
            and (r.price_band is None or r.price_band <= recommend.MAX_BAND[req.budget]))


def day_pool(day: Day, req: RouteRequest, stage_name: str, rank: dict[str, int]) -> list[PlaceRow]:
    """그날 후보 풀: 무리 중 그날 쉬지 않는 곳, 그날 출발점 반경 안(이동 범위). 하루 최소 장소 수(5곳)가 안 되면 반경을
    넓히고(근처 → 시내 곳곳 → 무리 전체) relaxed에 radius를 남긴다. 순서는 MMR 순(rank)."""
    assert day.start is not None
    weekday = day.trip_date.isoweekday()
    open_ = sorted((r for r in day.pool if not recommend.closed_on(r, weekday)), key=lambda r: rank[r.id])
    need = llm.PICK_RANGE["multi"][0]
    stage = stage_name
    radius = recommend.radius_of(req, stage)

    def within(rad: int | None) -> list[PlaceRow]:
        return [r for r in open_ if rad is None or recommend.distance_m(day.start.point, (r.lat, r.lng)) <= rad]

    pool = within(radius)
    while len(pool) + len(day.must) < need and radius is not None:
        stage = recommend.EXPAND.get(stage, "")
        radius = recommend.radius_of(req, stage) if stage else None
        pool = within(radius)
        if "radius" not in day.relaxed:
            day.relaxed.append("radius")
    day.radius = radius
    return pool


async def produce(req: RouteRequest, svc: pipeline.Services, st: pipeline._State, emit) -> None:
    emit(StageEvent(name="filtering"))
    control = req
    regions = req.trip_regions()
    base = {r: REGIONS[r][0] for r in regions}
    cities = list(dict.fromkeys(base.values()))
    # 3차 T1-2: 문장은 도시마다 그 도시 지명 사전으로 읽는다(걷기·범위·꼭 갈 곳 단서는 도시와 무관). 문장 출발지·숙소·near
    # 지역은 그 지명이 있는 도시의 날에만(noted_by). st.kw_hints(rec_log 요약·반영 태그)는 출발점이 나온 도시, 없으면 지명이
    # 나온 첫 도시, 그것도 없으면 첫 도시의 것
    kw = {c: note_parser.parse(req.note, c, cities) for c in cities}
    noted_by = {c: n for c in cities if (n := recommend.note_start(kw[c], control.range))}
    note_city = next((c for c in cities if c in noted_by), next((c for c in cities if kw[c].areas), cities[0]))
    st.kw_hints = kw[note_city]
    st.less_walking = note_parser.effective_less_walking(control.less_walking, st.kw_hints.less_walking_hint)
    infos = {c.code: c for c in await asyncio.to_thread(svc.repo.cities)}
    if any(base[r] not in infos for r in regions):
        raise pipeline._Abort(ErrorCode.INTERNAL, "도시 정보가 없습니다")
    indexes = {c: await svc.vectors.get(svc.repo, c, svc.embedder.model) for c in cities}
    merged = embed.VectorIndex({k: v for idx in indexes.values() for k, v in idx.vecs.items()}, {})
    note_task = None
    if not req.note:
        st.embed_status = "no_note"
    elif not len(merged):
        st.embed_status = "no_vectors"
        pipeline.log.warning("장소 벡터 없음 — 메모를 후보 고르기에 쓰지 못함")
    else:
        note_task = asyncio.create_task(embed.embed_note(svc.embedder, req.note, svc.embed_settings.timeout_s))
    try:
        rows_by_city = {c: await asyncio.to_thread(svc.repo.places, c) for c in cities}
    except BaseException:
        if note_task:
            note_task.cancel()
        raise
    note_vec = None
    if note_task:
        note_vec, st.embed_status, st.embed_tokens, st.embed_ms = await note_task
        if note_vec is None:
            pipeline.log.warning("메모 임베딩 실패 %s — 메모 없이 후보를 고름", st.embed_status)
    all_rows = [r for c in cities for r in rows_by_city[c]]
    city_of = {r.id: c for c in cities for r in rows_by_city[c]}
    must = await pipeline._must_visit(control, st, all_rows, svc, merged, [infos[c] for c in cities])
    city_of |= st.custom_city  # D-081 지도에서 고른 임시 장소: 그 좌표가 든 도시
    must_ids = {m.id for m in must}

    # 문장 출발지·숙소(D-079 A안: 입력 칸 없이 문장에서)·near 지역 → 그 도시의 모든 날 출발점
    noted = noted_by.get(note_city)
    eff_range = note_parser.effective_range(control.range, st.kw_hints, noted[0] if noted else None)
    st.range = eff_range  # rec_log note_hints.applied가 단일 루트처럼 실제로 쓴 범위로 판단
    req = req.model_copy(update={"range": eff_range, "less_walking": st.less_walking})
    stage = recommend.RANGES[eff_range]

    pools = {r: [x for x in rows_by_city[base[r]] if _keep(x, req) and x.id not in must_ids] for r in regions}
    # 같은 브랜드 여러 지점이 다른 날에 나뉘어 들어가지 않게 묶음 풀에서 한 곳만(일수 × 하루 하한보다 적어지면 되살림)
    pools = {r: recommend.dedupe_brands(pools[r], must, req.days * DAY_MIN_CANDIDATES) for r in regions}
    day_regions = assign_regions(regions, req.days, {r: len(pools[r]) for r in regions})
    rng = random.Random(st.seed)
    days: list[Day] = []
    rank: dict[str, int] = {}
    for r in regions:
        k = day_regions.count(r)
        region_must = [m for m in must if city_of[m.id] == base[r]]
        if len(pools[r]) + len(region_must) < k * DAY_MIN_CANDIDATES:
            raise pipeline._Abort(ErrorCode.NOT_ENOUGH_CANDIDATES, "여행 일수를 줄이거나 테마를 하나 더 골라 보세요")
        ids = embed.mmr_order([x.id for x in pools[r]], indexes[base[r]], note_vec,
                              lam=svc.embed_settings.mmr_lambda, noise=svc.embed_settings.mmr_noise, rng=rng)
        rank |= {pid: n for n, pid in enumerate(ids)}
        for group in split_days(pools[r], k, rng):
            n = len(days) + 1
            days.append(Day(n, r, infos[base[r]], req.trip_date + timedelta(days=n - 1), group))
    for m in must:  # 중심이 가장 가까운 그 도시의 날 하루에만(같으면 앞 날)
        mine = [d for d in days if d.city.code == city_of[m.id]]
        best = min(mine, key=lambda d: (recommend.distance_m((m.lat, m.lng), centroid(d.pool or [m])), d.day))
        best.must.append(m)
    stations = {c: await asyncio.to_thread(svc.repo.stations, c) for c in cities}

    def prepare(d: Day, code: str, source: str) -> None:
        """그 출발점으로 그날 후보를 고른다(반경·휴무·하루 후보 수). 날마다 seed에서 만든 난수라 몇 번 다시 골라도 같은 결과."""
        d.start, d.relaxed = recommend.start_point(code, d.city, source), []
        day_req = req.model_copy(update={"trip_date": d.trip_date})
        try:
            d.cands = recommend.select_candidates(day_pool(d, day_req, eff_range, rank), day_req,
                                                  random.Random(f"{st.seed}-{d.day}"),
                                                  preordered=True, must=d.must, count=CANDIDATES_PER_DAY,
                                                  min_count=DAY_MIN_CANDIDATES)
        except recommend.NotEnoughCandidates:
            raise pipeline._Abort(ErrorCode.NOT_ENOUGH_CANDIDATES,
                                  "여행 일수를 줄이거나 테마를 하나 더 골라 보세요") from None

    def choices_for(less_walking: bool) -> dict[int, routing.Choices] | None:
        """지금 출발점·후보로 모든 날의 구간 수단. 꼭 갈 곳 없는 날 하나라도 상한 안 루트가 없으면 None
        (꼭 갈 곳 있는 날은 route_for가 상한 없이 고른다, D-065)."""
        out: dict[int, routing.Choices] = {}
        for d in days:
            out[d.day] = routing.choice_table(d.pts, stations[d.city.code], *routing.walking(less_walking))
            if not d.must and not pipeline.routable(d.cands, out[d.day], stage):
                return None
        return out

    def plan(less_walking: bool, keep_noted: bool) -> dict[int, routing.Choices] | None:
        """그 걷기 설정으로 날마다 출발점·후보를 정한다. 문장 출발점(숙소·출발지)에서 상한 안 루트가 없는 날(꼭 갈 곳 없음)은
        keep_noted면 실패, 아니면 그날만 자동 출발점."""
        for d in days:
            auto = auto_day_start(d.city, d.pool + d.must)
            day_noted = noted_by.get(d.city.code)
            if not day_noted:
                prepare(d, auto, "auto")
                continue
            prepare(d, *day_noted)
            if d.must or pipeline.routable(d.cands, routing.choice_table(
                    d.pts, stations[d.city.code], *routing.walking(less_walking)), stage):
                continue
            if keep_noted:
                return None
            prepare(d, auto, "auto")
        return choices_for(less_walking)

    # 걷기 설정과 출발점은 함께 정한다(모든 날 같은 설정). 단일 루트처럼 문장 출발점을 걷기 적게(문장)보다 먼저 지키고
    # (지금 설정 → 컨트롤 설정), 그래도 안 되면 안 되는 날만 자동 출발점(같은 순서)
    walk_opts = list(dict.fromkeys((st.less_walking, control.less_walking)))
    tables: dict[bool, dict[int, routing.Choices] | None] = {}
    for keep_noted in (True, False) if noted_by else (False,):
        for lw in walk_opts:
            if (got := await asyncio.to_thread(plan, lw, keep_noted)) is not None:
                tables[lw] = got
                break
        if tables:
            break
    else:
        raise pipeline._Abort(ErrorCode.NOT_ENOUGH_CANDIDATES, "이동 범위를 넓히거나 테마를 하나 더 골라 보세요")
    if lw != st.less_walking:
        st.less_walking = lw
        req = req.model_copy(update={"less_walking": lw})
    choices = tables[lw]
    st.note_start = next(((d.start.name_ko, d.start.source) for d in days  # D-080
                          if d.start.source.startswith("note_")), None)
    st.candidate_ids = [c.id for d in days for c in d.cands]
    st.relaxed = list(dict.fromkeys(x for d in days for x in d.relaxed))
    emit(StageEvent(name="selecting"))

    def rechoose(less_walking: bool) -> dict[int, routing.Choices] | None:
        """정한 출발점·후보로 다른 걷기 설정의 구간 수단(PS hints로 바꿀 때, 설정마다 한 번만 계산)."""
        if less_walking not in tables:
            tables[less_walking] = choices_for(less_walking)
        return tables[less_walking]

    rows = {c.id: c for d in days for c in d.cands}
    scores: dict[str, float] = {}
    intros: dict[str, str] = {}
    k_range = llm.PICK_RANGE["multi"]
    system = llm.system_prompt(req, [infos[c] for c in cities])

    async def set_less_walking(llm_less: bool | None) -> None:
        nonlocal choices
        want = note_parser.effective_less_walking(control.less_walking, st.kw_hints.less_walking_hint, llm_less)
        if want == st.less_walking:
            return
        new = await asyncio.to_thread(rechoose, want)
        if new is not None:
            choices, st.less_walking = new, want

    async def on_hints(h: llm.LlmHints) -> None:
        await set_less_walking(h.less_walking)

    until = asyncio.get_running_loop().time() + svc.settings.llm_timeout_s
    first_decided = asyncio.Event()  # 둘째 호출은 첫째가 루트(와 걷기 설정)를 정한 뒤에 정한다

    async def run_batch(n: int, batch: list[Day]) -> pipeline.Scored:
        cands = [c for d in batch for c in d.cands]
        intro_n = min(len(cands), DAY_PLACES_MAX * len(batch))  # 소개는 그 날들에 넣을 수 있는 장소 수만큼

        async def decide(by_id: dict[str, float]) -> None:
            if n:
                await first_decided.wait()
            # 그 호출의 모든 날을 먼저 정하고 한꺼번에 반영·전송(중간에 끊겨도 반쯤 보낸 날이 없게)
            ch = choices
            routed = await asyncio.to_thread(lambda: [pipeline.route_for(d.cands, by_id, ch[d.day], k_range, stage,
                                                                         d.must_ids) for d in batch])
            scores.update(by_id)
            for d, r in zip(batch, routed):
                d.order, d.leg_cap = r.order, r.leg_cap
                d.relaxed += [x for x in r.relaxed if x not in d.relaxed]
                for pid in d.order:
                    emit(pipeline._place_event(pipeline.Pick(rows[pid], None), day=d.day))
            if n == 0:  # 첫 호출의 소개 스트림을 기다리지 않고 둘째 호출이 정하게
                first_decided.set()

        try:
            user = llm.build_user_prompt([pipeline._candidate(a, r, r.id in st.must_ids)
                                          for a, r in zip(llm.MULTI_ALIASES, cands)],
                                         req, None, intro_n, cities=cities)
            s = await pipeline._score(svc, st, cands, user, system, decide, on_hints if n == 0 else None,
                                      until=until, intro_limit=intro_n)
            if not s.decided:
                if n == 0:  # 아직 정한 날이 없으므로 단일 루트와 같이 걷기 싫음은 키워드 규칙만
                    st.llm_hints = None
                    await set_less_walking(None)
                await decide(pipeline.rank_scores(cands))  # 대체 결과의 소개는 템플릿(정본 4번)
            return s
        finally:  # 첫 호출이 정하지 못하고 끝나도(오류·취소) 둘째가 영영 기다리지 않게
            if n == 0:
                first_decided.set()

    tasks = [asyncio.create_task(run_batch(n, b)) for n, b in enumerate(batches(days))]
    try:
        results = await asyncio.gather(*tasks)
    finally:  # 한 호출이 실패·취소되면 다른 호출도 멈춘다
        for t in tasks:
            t.cancel()
    for s in results:
        st.fallback_reason = st.fallback_reason or s.fallback_reason
        st.retry_reason = st.retry_reason or s.retry_reason
        intros |= s.intros
    st.relaxed = list(dict.fromkeys(x for d in days for x in d.relaxed))
    st.picked_ids = [pid for d in days for pid in d.order]

    emit(StageEvent(name="routing"))
    walk_weight, walk_cap = routing.walking(st.less_walking)
    real = getattr(svc.walker, "real_calls", False)

    def walk_calls_out(n: int) -> None:  # 호출이 나가기 전에 더한다(도중에 끊겨도 정산에서 빠지지 않게)
        st.walk_calls += n
        if real:
            st.google_calls += n

    plans = await asyncio.gather(*(
        routing.plan(d.start.point, [rows[pid] for pid in d.order], svc.walker,
                     walk_timeout_s=svc.settings.walk_timeout_s, max_walk_calls=share, on_walk_calls=walk_calls_out,
                     stations=stations[d.city.code], walk_weight=walk_weight, walk_cap=walk_cap)
        for d, share in zip(days, routing.walk_call_shares(len(days)))))
    for d, plan in zip(days, plans):
        st.walk_failures += plan.walk_failures
        emit(RouteEvent(order=plan.order, legs=plan.legs, start=pipeline.start_event(d.start), day=d.day,
                        region=d.region, base_city=d.city.code, relaxed=d.relaxed))
    st.must_closed = [MustVisitClosed(id=m.id, name_ko=m.name_ko, weekday=d.trip_date.isoweekday(), day=d.day)
                      for d in days for m in d.must if recommend.closed_on(m, d.trip_date.isoweekday())]
    if st.must_meta is not None:
        st.must_meta["closed"] = len(st.must_closed)

    emit(StageEvent(name="writing"))
    picks = []
    for d in days:
        for pid in d.order:
            intro = pipeline._intro(pipeline.Pick(rows[pid], intros.get(pid)), req.note, st.must_phrases)
            emit(intro.model_copy(update={"day": d.day}))
            picks.append({"id": pid, "day": d.day, "badges": pipeline._badges(rows[pid]),
                          "intro": intro.model_dump(exclude={"type"})})
    changed = {**({"range": req.range} if req.range != control.range else {}),
               **({"less_walking": st.less_walking} if st.less_walking != control.less_walking else {})}
    st.result = {
        "order": st.picked_ids, "picks": picks, "scores": {pid: round(v, 2) for pid, v in scores.items()},
        # 날마다 바꾸기가 같은 조건을 쓰게(반경 None = 무리 전체, 상한 None = 꼭 갈 곳 때문에 없앰, 좌표는 남기지 않음)
        # candidates = 그날 후보(바꾸기는 이 안에서만 → 날짜 사이 중복 0)
        "days": [{"day": d.day, "region": d.region, "base_city": d.city.code, "order": d.order,
                  "candidates": [c.id for c in d.cands],
                  "limits": {"radius_m": d.radius, "leg_cap": d.leg_cap, "relaxed": d.relaxed,
                             "start_point": d.start.code, **changed}} for d in days],
    }
    st.multi_meta = {"days": len(days), "batches": len(batches(days)), "candidates": len(st.candidate_ids),
                     "start_sources": [d.start.source for d in days], "regions": day_regions}
    if req.lesser_known == "high" and st.picked_ids:
        st.community_pick_ratio = sum(rows[pid].is_community_pick for pid in st.picked_ids) / len(st.picked_ids)
