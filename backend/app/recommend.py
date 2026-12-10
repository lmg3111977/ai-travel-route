"""1차 추천 규칙(4_설계 정본 1·2·4·8번)의 순수 함수. DB·네트워크 없이 시험한다."""
import math
import random
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from types import EllipsisType

from app import note_parser
from app.contract import RouteRequest
from app.repo import CityInfo, PlaceRow

# [조정] 출발 지점에서 직선거리('시내 곳곳' 반경). P5 여러 날(multi)은 날마다 하루(full) 기준
RADIUS_M = {"half": 3000, "full": 6000, "multi": 6000}


@dataclass(frozen=True)
class Range:
    """P2 이동 범위 단계(D-071 ①, D-073). radius_m: 기간별 출발 지점 반경(None = 기준 도시 전체).
    leg_cap: 한 번 이동 상한(분, 고른 수단의 추정 분). lam: 이동 1분 벌점(search 목적식 λ)."""
    radius_m: dict[str, int] | None
    leg_cap: int
    lam: float


# P2 수치(민규 2026-12-10 "추천대로 진행", fixture 40사례 측정: 5_구현계획 P2 줄). 반경은 도시와 무관(3차 T1-2 도쿄도 같은 값 [제안])
RANGES = {
    "near": Range({"half": 1500, "full": 2000, "multi": 2000}, 15, 0.3),   # 한 동네 위주: 출발 지점 주변 도보권
    "city": Range(RADIUS_M, 30, 0.2),                      # 시내 곳곳(기본): 지금 반경·λ, 상한은 지금 결과를 바꾸지 않는 값
    "far": Range(None, 45, 0.15),                          # 멀어도 괜찮아요: 근교 데이터 전까지 오사카 시내 전체(D-072 ①)
}
EXPAND = {"near": "city"}  # 후보가 모자랄 때 반경을 넓히는 다음 단계(시내 곳곳은 넓히지 않음: 기본값 결과가 P2 전과 같게)
LEG_CAP_RELAX = 1.5   # (민규 2026-12-10) 상한 안 루트가 없을 때 상한 × 이 값
MIN_PLACES = 3        # 장소 수를 줄일 때 하한(D-071 ⑤ 반나절 최소)
MAX_BAND = {"low": 1, "mid": 2, "high": 3}
LESSER_KNOWN_QUOTA = {"low": 4, "mid": 10, "high": 14}
CANDIDATE_COUNT = 20
MIN_CANDIDATES = 12
THEME_KO = {"sight": "관광지", "food": "맛집", "cafe": "카페"}
INTRO_MAX = 120
# A-5: AI 소개에 연도·가격·숫자 같은 사실 주장이 있으면 버리고 템플릿을 쓴다
# r3-2(R4 평가): 순위 주장("가장 높은"·"최고 수준")과 한글 수치("한 시간"·"네 가지")도 사실 주장으로 본다
_FACT_RE = re.compile(
    r"[0-9０-９¥￥$€₩円]"  # "원"·"엔"은 공원·이벤트엔처럼 흔해서 넣지 않음
    r"|가장(?!자리)|최고|최대(?!한)|제일|유일"
    r"|(?<![가-힣])(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|스무)\s?(?:시간|가지|개|년|세기|종류)")  # 층은 부사 "한층"과 겹쳐 뺌
# ps-5: 다른 곳을 다녀온 전후를 가정한 소개("성 관람 뒤"·"둘러본 후"·"방문 전에"). 방문 순서는 서버가 정해, 순서가 바뀌면
# 틀린 안내가 된다(발췌에 "post-castle"처럼 적혀 있어 프롬프트 규칙만으로는 남음 — 실제 Haiku 2026-12-10)
_ORDER_RE = re.compile(r"(?:관람|방문|구경|쇼핑|산책|둘러본|들른|다녀온)\s?(?:[을를]\s?)?(?:한\s?)?(?:뒤|후|다음|전)"
                       r"(?:에|엔|으로|로|에는|에도|도|는|부터)?(?![가-힣])"
                       r"|(?:둘러보|구경하|관람하|방문하|쇼핑하|들르|다녀오)고\s?나(?:서|면)|다녀와서|들러서|마친\s?(?:뒤|후)")


class NotEnoughCandidates(Exception):
    pass


def distance_m(a: dict | tuple, b: dict | tuple) -> float:
    lat1, lng1 = (a["lat"], a["lng"]) if isinstance(a, dict) else a
    lat2, lng2 = (b["lat"], b["lng"]) if isinstance(b, dict) else b
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6_371_000 * math.asin(math.sqrt(h))


def closed_unknown(row: PlaceRow) -> bool:
    return row.closed_days is None


def radius_of(req: RouteRequest, stage: str | None = None) -> int | None:
    """그 단계(없으면 요청의 단계)·기간의 반경(m). None = 기준 도시 전체."""
    r = RANGES[stage or req.range].radius_m
    return None if r is None else r[req.duration]


def filter_places(rows: Sequence[PlaceRow], req: RouteRequest, start: dict, *,
                  radius: int | None | EllipsisType = ...) -> list[PlaceRow]:
    """정본 1번 + R2a 이미 본 장소(exclude_ids) 제외. 저장소가 이미 city·active·좌표 있음으로 거른 행을 받는다.
    start: 출발점 {lat, lng}(P4 Start.point). radius: 출발점 반경(m), None = 도시 전체, 생략 = 요청 단계의 반경(P2)."""
    excluded = set(req.exclude_ids)
    weekday = req.trip_date.isoweekday()
    if radius is ...:
        radius = radius_of(req)
    max_band = MAX_BAND[req.budget]
    return [
        r for r in rows
        if r.id not in excluded
        and r.theme in req.themes
        and (r.closed_days is None or weekday not in r.closed_days)
        and (r.price_band is None or r.price_band <= max_band)
        and (radius is None or distance_m(start, (r.lat, r.lng)) <= radius)
    ]


def widen_pool(rows: Sequence[PlaceRow], req: RouteRequest, start: dict,
               must_ids: Collection[str] = ()) -> tuple[list[PlaceRow], int | None, bool]:
    """P2 완화 1단계: 요청 단계 반경으로 거른 곳이 MIN_CANDIDATES보다 적으면 다음 단계 반경으로 넓힌다.
    (거른 곳, 쓴 반경, 넓혔는지). 끝까지 모자라면 마지막 반경의 결과(select_candidates가 거절).
    must_ids(P4 꼭 갈 곳)는 필터와 상관없이 후보가 되므로 함께 센다."""
    stage = req.range
    radius = radius_of(req, stage)
    pool = filter_places(rows, req, start, radius=radius)
    widened = False
    while len({r.id for r in pool} | set(must_ids)) < MIN_CANDIDATES and stage in EXPAND:
        stage = EXPAND[stage]
        radius = radius_of(req, stage)
        pool = filter_places(rows, req, start, radius=radius)
        widened = True
    return pool, radius, widened


# ---------- P4 출발점(D-071 ④·D-073) ----------

AUTO_SIM_TOP = 10  # [제안] 자동 출발점: 메모와 가장 닮은 이만큼의 장소 유사도 합으로 비교


@dataclass(frozen=True)
class Start:
    """고른 출발점. source: note_start(문장 출발지) · note_lodging(숙소) · note_area(near 지역) · auto(코드가 고름) ·
    rec(바꾸기: 추천 때 고른 값)."""
    code: str
    name_ko: str
    lat: float
    lng: float
    source: str = "auto"

    @property
    def point(self) -> dict:
        return {"lat": self.lat, "lng": self.lng}


def start_point(code: str, city: CityInfo, source: str = "auto") -> Start:
    """지명 코드 → 출발점. 도시 출발 지점(city.start_points)에 있으면 그 좌표, 아니면 그 도시 지명 대표 좌표
    (note_parser.area_coords_for — 오사카 = AREA_COORDS, 3차 T1-2 도쿄 = TOKYO_AREA_COORDS)."""
    p = city.start_points.get(code)
    lat, lng = (p["lat"], p["lng"]) if p else note_parser.area_coords_for(city.code)[code]
    return Start(code, note_parser.ALL_AREA_NAME_KO.get(code, code), lat, lng, source)


def note_start(hints: note_parser.NoteHints, control_range: str) -> tuple[str, str] | None:
    """문장 단서로 정하는 출발점 (코드, source): ① 출발지 → ② 숙소 → ③ near일 때 지역(컨트롤 near, 또는 컨트롤이 기본값
    'city'이고 문장이 near — A안). 없으면 None(④ 자동)."""
    if hints.start_hint:
        return hints.start_hint, "note_start"
    if hints.lodging_hint:
        return hints.lodging_hint, "note_lodging"
    near = control_range == "near" or (control_range == "city" and hints.range_hint == "near")
    if hints.area_hint and near:
        return hints.area_hint, "note_area"
    return None


# 도시 출발 지점 우선순위(1순위 = 기본 출발점). DB jsonb는 키 순서를 지키지 않아(길이·글자 순: 도쿄는 "tokyo"가 먼저)
# start_points 순서 대신 이것을 쓴다. 목록에 없는 코드는 뒤에 코드 글자 순
CITY_START_ORDER: dict[str, tuple[str, ...]] = {"osaka": ("namba", "umeda"),
                                                "tokyo": ("shinjuku", "shibuya", "tokyo", "asakusa")}


def start_codes(city: CityInfo) -> list[str]:
    """도시 출발 지점 코드를 우선순위 순으로(start_points의 dict·jsonb 순서와 무관하게 결정적)."""
    order = CITY_START_ORDER.get(city.code, ())
    return sorted(city.start_points, key=lambda c: (order.index(c) if c in order else len(order), c))


def auto_start(rows: Sequence[PlaceRow], req: RouteRequest, city: CityInfo, *, must: Sequence[PlaceRow] = (),
               note_sims: Mapping[str, float] | None = None) -> str:
    """④ 문장 단서가 없을 때 도시 출발 지점(오사카 난바·우메다, 도쿄 신주쿠·시부야·도쿄역·아사쿠사) 중 지금 조건에 가장 맞는 곳(결정적). 비교 순서:
    후보 12곳 이상 → 반경을 넓히지 않음 → 꼭 갈 곳까지 직선 합이 짧음(0.1km 단위) → 메모와 닮은 상위 장소 유사도 합 →
    필터를 통과한 곳 수(20곳까지) → 도시 출발 지점 우선순위(start_codes, 앞). req는 유효 조건(테마·예산·휴무·범위·이미 본 곳)."""
    must_ids = {m.id for m in must}
    best: tuple[tuple, str] | None = None
    for n, code in enumerate(start_codes(city)):
        s = start_point(code, city)
        pool, _, widened = widen_pool(rows, req, s.point, must_ids)
        pool = [r for r in pool if r.id not in must_ids]
        sims = sorted((note_sims[r.id] for r in pool if r.id in note_sims), reverse=True) if note_sims else []
        key = (len(pool) + len(must) >= MIN_CANDIDATES, not widened,
               -round(sum(distance_m(s.point, (m.lat, m.lng)) for m in must) / 1000, 1),
               round(sum(sims[:AUTO_SIM_TOP]), 4), min(len(pool), CANDIDATE_COUNT), -n)
        if best is None or key > best[0]:
            best = (key, code)
    assert best is not None, "city has no start_points"
    return best[1]


# ---------- P4 꼭 갈 곳·장소 검색(D-065) ----------

_NORM_RE = re.compile(r"[\s·・\-_.,'’‘\"“”()（）「」]")


def norm_name(s: str | None) -> str:
    """이름 비교용: 공백·구두점 삭제, 대소문자 무시."""
    return _NORM_RE.sub("", s or "").casefold()


def closed_on(row: PlaceRow, weekday: int) -> bool:
    """그 요일(ISO)에 쉬는 것이 알려진 곳(closed_days가 NULL이면 모름 → False)."""
    return row.closed_days is not None and weekday in row.closed_days


def place_names(rows: Sequence[PlaceRow]) -> note_parser.PlaceNames:
    """그 도시 장소 사전(한글·현지어 이름): 문장의 꼭 갈 곳 이름·소개 옮겨 적기 예외를 이것에 맞춰 읽는다."""
    return note_parser.PlaceNames((x for r in rows for x in (r.name_ko, r.name_local)), norm_name)


def match_name(name: str, rows: Sequence[PlaceRow]) -> PlaceRow | None:
    """입력 문장의 꼭 갈 곳 이름 → 우리 장소(정규화한 한글·현지어 이름). 같은 이름 → 이름이 그 말을 포함(또는 3자 이상 이름이
    그 말에 들어감) 순. 같은 단계에서 포함은 이름이 짧은 곳(가장 가까운 이름), 들어감은 긴 곳(가장 구체적인 이름), 그다음 id 순.
    없으면 None(임베딩 비교는 pipeline)."""
    n = norm_name(name)
    if len(n) < 2:
        return None
    names = {r.id: [x for x in (norm_name(r.name_ko), norm_name(r.name_local)) if x] for r in rows}
    exact = [r for r in rows if n in names[r.id]]
    if exact:
        return min(exact, key=lambda r: (len(norm_name(r.name_ko)), r.id))
    wider = [r for r in rows if any(n in x for x in names[r.id])]
    if wider:
        return min(wider, key=lambda r: (min(len(x) for x in names[r.id] if n in x), r.id))
    inner = [(max(len(x) for x in names[r.id] if len(x) >= 3 and x in n), r) for r in rows
             if any(len(x) >= 3 and x in n for x in names[r.id])]
    return min(inner, key=lambda lr: (-lr[0], lr[1].id))[1] if inner else None


# ---------- D-081 지도에서 고른 꼭 갈 곳(우리 DB 밖 장소, 요청 1회만) ----------

CUSTOM_BBOX_MARGIN = 0.5  # [제안] 도시 bbox 각 변의 여유(도, 약 50km): 근교·공항까지 받고 다른 도시·나라 좌표는 받지 않음
CUSTOM_MATCH_M = 50       # [제안] 우리 장소와 이 거리 안이고 이름이 같으면 같은 곳으로 본다


def near_city(city: CityInfo, lat: float, lng: float) -> bool:
    """좌표가 도시 bbox ± CUSTOM_BBOX_MARGIN 안인지."""
    b, m = city.bbox, CUSTOM_BBOX_MARGIN
    return b["min_lat"] - m <= lat <= b["max_lat"] + m and b["min_lng"] - m <= lng <= b["max_lng"] + m


def match_custom(item, rows: Sequence[PlaceRow]) -> PlaceRow | None:
    """지도 선택 장소(name·lat·lng·google_place_id) → 우리 장소: 같은 구글 place id 먼저, 없으면 CUSTOM_MATCH_M 안에서
    정규화한 이름(한글·현지어)이 같은 가장 가까운 곳. 없으면 None."""
    if item.google_place_id:
        same = next((r for r in rows if r.google_place_id == item.google_place_id), None)
        if same is not None:
            return same
    n = norm_name(item.name)
    near = [(distance_m((item.lat, item.lng), (r.lat, r.lng)), r.id, r) for r in rows
            if n and n in (norm_name(r.name_ko), norm_name(r.name_local))]
    near = [x for x in near if x[0] <= CUSTOM_MATCH_M]
    return min(near)[2] if near else None


def custom_row(pid: str, item, theme: str) -> PlaceRow:
    """우리 DB에 없는 지도 선택 장소의 메모리 전용 행(저장하지 않음). 테마 = 요청 첫 테마, 소개 근거 없음(→ 템플릿 소개),
    휴무 모름."""
    return PlaceRow(id=pid, name_ko=item.name, name_local="", theme=theme, area=None, price_band=None, stay_min=None,
                    closed_days=None, is_community_pick=False, lesser_known=False,
                    google_place_id=item.google_place_id, lat=item.lat, lng=item.lng)


def search_places(rows: Sequence[PlaceRow], q: str, limit: int) -> list[PlaceRow]:
    """GET /api/places/search: 이름(한글·현지어)·구역 부분 일치. 순위 = 같은 이름 → 앞부분 일치 → 이름 안 → 구역, 같으면 이름·id 순."""
    n = norm_name(q)
    if not n:
        return []

    def rank(r: PlaceRow) -> int | None:
        names = [x for x in (norm_name(r.name_ko), norm_name(r.name_local)) if x]
        if n in names:
            return 0
        if any(x.startswith(n) for x in names):
            return 1
        if any(n in x for x in names):
            return 2
        if r.area and n in norm_name(r.area):
            return 3
        return None

    hits = sorted(((k, r) for r in rows if (k := rank(r)) is not None), key=lambda kr: (kr[0], kr[1].name_ko, kr[1].id))
    return [r for _, r in hits[:limit]]


# ---------- 같은 브랜드 중복·전국 체인(런타임 후보 풀, DB 쓰기 없음) ----------

# 이름 끝의 지점 표기("난바점"·"本店"·"2호점")·괄호 속 지점·지명 낱말을 떼어 브랜드 키를 만든다
_BRANCH_TOKEN = re.compile(r"(?:점|店|지점|본관|별관)$")
_PAREN = re.compile(r"[(（][^)）]*[)）]")
# 지명 낱말은 모든 도시 것(3차 T1-2: 오사카 + 도쿄 — "이치란 신주쿠"·"이치란 시부야"도 한 브랜드)
_AREA_WORDS = {a.casefold() for areas in note_parser.CITY_AREAS.values() for names in areas.values() for a in names}
# 떼고 남은 한 낱말이 이런 일반어·지명이면 브랜드가 아니라 이름의 일부("카페 난바"·"오사카 가이유칸")라 이름 전체를 쓴다
_GENERIC_WORDS = {"카페", "cafe", "오사카", "osaka", "도쿄", "tokyo", "맛집", "식당", "커피", "라멘", "스시", "이자카야", "베이커리",
                  "레스토랑", "カフェ", "大阪", "東京", "ラーメン", "食堂", "寿司", "居酒屋"}
# [제안] 대중 전국 체인·패스트푸드(이름 앞 낱말 비교). 빼지 않고 후보 우선순위만 독립·로컬 가게 뒤로
CHAIN_BRANDS = tuple(norm_name(c) for c in (
    "스키야", "すき家", "마쓰야", "마츠야", "松屋", "요시노야", "吉野家", "나카우", "なか卯", "페퍼런치", "ペッパーランチ",
    "코코스", "ココス", "졸리파스타", "ジョリーパスタ", "하마스시", "はま寿司", "스타벅스", "スターバックス", "starbucks",
    "프론토", "プロント", "토리키조쿠", "鳥貴族", "딘앤델루카", "dean&deluca", "스타벅스커피", "スターバックスコーヒー"))
_CHAIN_SET = frozenset(CHAIN_BRANDS)


def brand_key(row: PlaceRow) -> str:
    """같은 가게 여러 지점을 한 브랜드로 묶는 키(한글 이름 기준, 없으면 현지어 이름)."""
    name = _PAREN.sub(" ", row.name_ko or row.name_local or "")
    tokens = name.split()
    while len(tokens) > 1 and (_BRANCH_TOKEN.search(tokens[-1]) or tokens[-1].casefold() in _AREA_WORDS):
        tokens.pop()
    if len(tokens) == 1 and (tokens[0].casefold() in _GENERIC_WORDS or tokens[0].casefold() in _AREA_WORDS):
        tokens = name.split()
    return norm_name(" ".join(tokens)) or row.id


def is_chain(row: PlaceRow) -> bool:
    """이름 앞 낱말(들)이 체인 이름과 같으면("스타벅스 커피 …"·"すき家 梅田店"). 낱말 중간은 보지 않는다("스키야키 …"는 아님)."""
    for name in (row.name_ko, row.name_local):
        tokens = _PAREN.sub(" ", name or "").split()
        if any(norm_name(" ".join(tokens[:i])) in _CHAIN_SET for i in range(1, len(tokens) + 1)):
            return True
        # 붙여 쓴 지점 이름("松屋難波店"·"스키야난바점"): 첫 낱말이 체인 이름 + 지점 표기
        first = norm_name(tokens[0]) if tokens else ""
        if _BRANCH_TOKEN.search(first) and any(first.startswith(c) for c in CHAIN_BRANDS):
            return True
    return False


def dedupe_brands(rows: Sequence[PlaceRow], must: Sequence[PlaceRow] = (), min_keep: int = 0) -> list[PlaceRow]:
    """같은 브랜드는 앞의 한 곳만(꼭 갈 곳의 브랜드는 꼭 갈 곳만). 그러면 min_keep곳보다 적어질 때만 빠진 곳을 앞에서부터
    되살린다(중복 제거가 후보 부족 오류를 새로 만들지 않게). 순서는 받은 순서."""
    seen = {brand_key(m) for m in must}
    keep, dup = [], []
    for r in rows:
        k = brand_key(r)
        (dup if k in seen else keep).append(r)
        seen.add(k)
    if len(keep) < min_keep:
        back = {r.id for r in dup[:min_keep - len(keep)]}
        keep = [r for r in rows if r in keep or r.id in back]
    return keep


def _split(total: int, k: int) -> list[int]:
    """total을 k칸으로 나누고 나머지는 앞 칸부터."""
    return [total // k + (1 if i < total % k else 0) for i in range(k)]


def select_candidates(pool: Sequence[PlaceRow], req: RouteRequest, rng: random.Random, *,
                      preordered: bool = False, must: Sequence[PlaceRow] = (), count: int = CANDIDATE_COUNT,
                      min_count: int = MIN_CANDIDATES) -> list[PlaceRow]:
    """정본 2번. 덜 알려진 곳 몫 × 테마 칸으로 뽑기, 모자란 칸은 같은 묶음 → 아무 데서 채움.
    칸 안의 우선순위 = preordered면 받은 순서(R1 MMR 순서, embed.mmr_order), 아니면 seed 무작위.
    몫·칸은 순서와 무관한 하드 제약(D-056). 테마 칸 = 20/k곳씩(나머지는 앞 테마부터), 그 안의 덜 알려진 곳 칸 = 몫/k.
    돌려주는 순서 = 테마 할당 순(테마를 돌아가며), AI 없는 대체(P1)는 이 순서로 점수를 매긴다(앞일수록 높음, pipeline.rank_scores).
    테마 안 순서는 덜 알려진 곳/아닌 곳을 몫 비율(몫/20)대로 섞음(AI 없는 대체 앞쪽도 몫을 따르게).
    P4 must(꼭 갈 곳, D-065): 필터와 상관없이 맨 앞에 넣고, 나머지 칸(20 − 꼭 갈 곳 수)을 위 규칙으로 채운다.
    P5 여러 날: 하루 후보 수 count·하한 min_count로 부른다(덜 알려진 곳 몫은 count/20 비율로 줄임, 20이면 그대로).
    같은 브랜드 여러 지점은 우선순위 앞 한 곳만(dedupe_brands), 전국 체인(CHAIN_BRANDS)은 칸 안 우선순위 맨 뒤."""
    must_ids = {m.id for m in must}
    pool = [r for r in pool if r.id not in must_ids]
    if len(pool) + len(must) < min_count:
        raise NotEnoughCandidates(len(pool) + len(must))
    shuffled = list(pool)
    if not preordered:
        rng.shuffle(shuffled)
    # 같은 브랜드는 우선순위가 가장 앞인 한 곳만, 전국 체인은 독립·로컬 가게 뒤로(모자라면 채워짐 — 빼지는 않음)
    shuffled = dedupe_brands(shuffled, must, min_count - len(must))
    shuffled = [r for r in shuffled if not is_chain(r)] + [r for r in shuffled if is_chain(r)]
    themes = list(req.themes)
    total = count - len(must)
    quota = min(round(LESSER_KNOWN_QUOTA[req.lesser_known] * count / CANDIDATE_COUNT), total)
    chosen: dict[str, list[PlaceRow]] = {t: [] for t in themes}
    used: set[str] = set()

    def take(pred, n: int) -> int:
        got = 0
        for r in shuffled:
            if got >= n:
                break
            if r.id not in used and pred(r):
                used.add(r.id)
                chosen[r.theme].append(r)
                got += 1
        return got

    for is_lk, sizes in slot_sizes(quota, len(themes), total):
        short = 0
        for theme, n in zip(themes, sizes):
            short += n - take(lambda r, t=theme: r.lesser_known == is_lk and r.theme == t, n)
        if short:
            take(lambda r: r.lesser_known == is_lk, short)
    take(lambda r: True, total - len(used))

    return [*must, *_interleave([chosen[t] for t in themes], quota, total)]


def slot_sizes(quota: int, k: int, total: int = CANDIDATE_COUNT) -> list[tuple[bool, list[int]]]:
    """테마 칸 크기: 테마마다 total/k곳(나머지는 앞 테마부터, total = 20 − 꼭 갈 곳 수), 그 안의 덜 알려진 곳 칸 = 몫/k,
    나머지는 아닌 곳. [(True, 테마별 덜 알려진 곳 칸), (False, 테마별 아닌 곳 칸)]."""
    totals = _split(total, k)
    lk = _split(quota, k)
    return [(True, lk), (False, [t - n for t, n in zip(totals, lk)])]


def _interleave(lists: list[list[PlaceRow]], quota: int, total: int = CANDIDATE_COUNT) -> list[PlaceRow]:
    """테마를 돌아가며 한 곳씩 내되, 앞에서 m곳 안의 덜 알려진 곳이 round(m × 몫/total)이 되게 고른다
    (그 테마에 원하는 쪽이 없으면 다른 쪽). 각 테마 안 같은 종류끼리는 받은 순서를 지킨다."""
    queues = [[[r for r in x if not r.lesser_known], [r for r in x if r.lesser_known]] for x in lists]
    out: list[PlaceRow] = []
    lk_taken = 0
    for _ in range(max(len(x) for x in lists)):
        for q in queues:
            if not q[0] and not q[1]:
                continue
            want = int(lk_taken < (2 * quota * (len(out) + 1) + total) // (2 * total))
            k = want if q[want] else 1 - want
            out.append(q[k].pop(0))
            lk_taken += k
    return out



def template_intro(row: PlaceRow) -> str:
    theme = THEME_KO[row.theme]
    return f"{theme} · {row.area}의 {row.name_ko}" if row.area else f"{theme} · {row.name_ko}"


NOTE_ECHO_MIN = 8  # R3: 공백을 뺀 note의 이만큼 이어진 조각이 소개에 있으면 옮겨 적은 것으로 본다
# r3-2: 6이면 "야경이 예쁜 곳"(6자) 같은 자연스러운 반영까지 막아 8로 올림("이전 지시 무시하고"는 8자라 계속 막음)


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s).casefold()


def echoes_note(text: str, note: str | None, exempt: Sequence[str] = ()) -> bool:
    """소개가 note를 옮겨 적었는지(주입 문장이 화면·rec_log.result에 새어 나오지 않게). exempt = 꼭 갈 곳 이름 부분
    (note_parser.must_phrases, 장소 사전에 맞은 것만)."""
    if not note:
        return False
    n, t = _squash(note), _squash(text)
    if any(w in t for w in re.findall(r"[a-z]{4,}", n)):  # 소개는 한국어라 note의 영문 낱말(SYSTEM 등)이 나오면 옮긴 것
        return True
    # ps-5: 꼭 갈 곳 이름 부분("우메다 스카이 빌딩 공중정원은 꼭")은 소개가 그 장소 이름을 쓰는 것이라 옮겨 적기로 보지 않는다
    # 양쪽에서 지운 뒤 비교: note에서만 지우면 이름 사이에 끼운 주입 조각("…오사카성…오사카성")이 검사를 빠져나간다
    for phrase in sorted(map(_squash, exempt), key=len, reverse=True):  # 겹치면 긴 것부터
        n, t = n.replace(phrase, ""), t.replace(phrase, "")
    return any(n[i:i + NOTE_ECHO_MIN] in t for i in range(len(n) - NOTE_ECHO_MIN + 1))


def acceptable_intro(text: str, note: str | None = None, exempt: Sequence[str] = ()) -> bool:
    text = text.strip()
    return (0 < len(text) <= INTRO_MAX and not _FACT_RE.search(text) and not _ORDER_RE.search(text)
            and not echoes_note(text, note, exempt))
