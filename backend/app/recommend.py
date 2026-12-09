"""1차 추천 규칙(4_설계 정본 1·2·4·8번)의 순수 함수. DB·네트워크 없이 시험한다."""
import math
import random
import re
from collections.abc import Sequence

from app.contract import RouteRequest
from app.repo import CityInfo, PlaceRow

RADIUS_M = {"half": 3000, "full": 6000}          # [조정] 출발 지점에서 직선거리
MAX_BAND = {"low": 1, "mid": 2, "high": 3}
LESSER_KNOWN_QUOTA = {"low": 4, "mid": 10, "high": 14}
CANDIDATE_COUNT = 20
MIN_CANDIDATES = 12
FALLBACK_COUNT = {"half": 4, "full": 6}          # [제안] AI 없는 대체의 장소 수(정본 개수 범위 안)
SPARE_COUNT = 2
DEFAULT_STAY = {"sight": 60, "food": 60, "cafe": 40}
STAY_RANGE = (15, 240)
THEME_KO = {"sight": "관광지", "food": "맛집", "cafe": "카페"}
INTRO_MAX = 120
# A-5: AI 소개에 연도·가격·숫자 같은 사실 주장이 있으면 버리고 템플릿을 쓴다
# r3-2(R4 평가): 순위 주장("가장 높은"·"최고 수준")과 한글 수치("한 시간"·"네 가지")도 사실 주장으로 본다
_FACT_RE = re.compile(
    r"[0-9０-９¥￥$€₩円]"  # "원"·"엔"은 공원·이벤트엔처럼 흔해서 넣지 않음
    r"|가장(?!자리)|최고|최대(?!한)|제일|유일"
    r"|(?<![가-힣])(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|스무)\s?(?:시간|가지|개|년|세기|종류)")  # 층은 부사 "한층"과 겹쳐 뺌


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


def filter_places(rows: Sequence[PlaceRow], req: RouteRequest, city: CityInfo) -> list[PlaceRow]:
    """정본 1번 + R2a 이미 본 장소(exclude_ids) 제외. 저장소가 이미 city·active·좌표 있음으로 거른 행을 받는다."""
    excluded = set(req.exclude_ids)
    weekday = req.trip_date.isoweekday()
    start = city.start_points[req.start_point]
    radius = RADIUS_M[req.duration]
    max_band = MAX_BAND[req.budget]
    return [
        r for r in rows
        if r.id not in excluded
        and r.theme in req.themes
        and (r.closed_days is None or weekday not in r.closed_days)
        and (r.price_band is None or r.price_band <= max_band)
        and distance_m(start, (r.lat, r.lng)) <= radius
    ]


def _split(total: int, k: int) -> list[int]:
    """total을 k칸으로 나누고 나머지는 앞 칸부터."""
    return [total // k + (1 if i < total % k else 0) for i in range(k)]


def select_candidates(pool: Sequence[PlaceRow], req: RouteRequest, rng: random.Random, *,
                      preordered: bool = False) -> list[PlaceRow]:
    """정본 2번. 덜 알려진 곳 몫 × 테마 칸으로 뽑기, 모자란 칸은 같은 묶음 → 아무 데서 채움.
    칸 안의 우선순위 = preordered면 받은 순서(R1 MMR 순서, embed.mmr_order), 아니면 seed 무작위.
    몫·칸은 순서와 무관한 하드 제약(D-056). 테마 칸 = 20/k곳씩(나머지는 앞 테마부터), 그 안의 덜 알려진 곳 칸 = 몫/k.
    돌려주는 순서 = 테마 할당 순(테마를 돌아가며), AI 없는 대체는 앞쪽을 쓴다.
    테마 안 순서는 덜 알려진 곳/아닌 곳을 몫 비율(몫/20)대로 섞음(AI 없는 대체 앞쪽도 몫을 따르게)."""
    if len(pool) < MIN_CANDIDATES:
        raise NotEnoughCandidates(len(pool))
    shuffled = list(pool)
    if not preordered:
        rng.shuffle(shuffled)
    themes = list(req.themes)
    quota = min(LESSER_KNOWN_QUOTA[req.lesser_known], CANDIDATE_COUNT)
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

    for is_lk, sizes in slot_sizes(quota, len(themes)):
        short = 0
        for theme, n in zip(themes, sizes):
            short += n - take(lambda r, t=theme: r.lesser_known == is_lk and r.theme == t, n)
        if short:
            take(lambda r: r.lesser_known == is_lk, short)
    take(lambda r: True, CANDIDATE_COUNT - len(used))

    return _interleave([chosen[t] for t in themes], quota)


def slot_sizes(quota: int, k: int) -> list[tuple[bool, list[int]]]:
    """테마 칸 크기: 테마마다 20/k곳(나머지는 앞 테마부터), 그 안의 덜 알려진 곳 칸 = 몫/k, 나머지는 아닌 곳.
    [(True, 테마별 덜 알려진 곳 칸), (False, 테마별 아닌 곳 칸)]."""
    totals = _split(CANDIDATE_COUNT, k)
    lk = _split(quota, k)
    return [(True, lk), (False, [t - n for t, n in zip(totals, lk)])]


def _interleave(lists: list[list[PlaceRow]], quota: int) -> list[PlaceRow]:
    """테마를 돌아가며 한 곳씩 내되, 앞에서 m곳 안의 덜 알려진 곳이 round(m × 몫/20)이 되게 고른다
    (그 테마에 원하는 쪽이 없으면 다른 쪽). 각 테마 안 같은 종류끼리는 받은 순서를 지킨다."""
    queues = [[[r for r in x if not r.lesser_known], [r for r in x if r.lesser_known]] for x in lists]
    out: list[PlaceRow] = []
    lk_taken = 0
    for _ in range(max(len(x) for x in lists)):
        for q in queues:
            if not q[0] and not q[1]:
                continue
            want = int(lk_taken < (2 * quota * (len(out) + 1) + CANDIDATE_COUNT) // (2 * CANDIDATE_COUNT))
            k = want if q[want] else 1 - want
            out.append(q[k].pop(0))
            lk_taken += k
    return out


def fallback_picks(cands: Sequence[PlaceRow], duration: str) -> tuple[list[PlaceRow], list[PlaceRow]]:
    n = FALLBACK_COUNT[duration]
    return list(cands[:n]), list(cands[n:n + SPARE_COUNT])


def template_intro(row: PlaceRow) -> str:
    theme = THEME_KO[row.theme]
    return f"{theme} · {row.area}의 {row.name_ko}" if row.area else f"{theme} · {row.name_ko}"


NOTE_ECHO_MIN = 8  # R3: 공백을 뺀 note의 이만큼 이어진 조각이 소개에 있으면 옮겨 적은 것으로 본다
# r3-2: 6이면 "야경이 예쁜 곳"(6자) 같은 자연스러운 반영까지 막아 8로 올림("이전 지시 무시하고"는 8자라 계속 막음)


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s).casefold()


def echoes_note(text: str, note: str | None) -> bool:
    """소개가 note를 옮겨 적었는지(주입 문장이 화면·rec_log.result에 새어 나오지 않게)."""
    if not note:
        return False
    n, t = _squash(note), _squash(text)
    if any(w in t for w in re.findall(r"[a-z]{4,}", n)):  # 소개는 한국어라 note의 영문 낱말(SYSTEM 등)이 나오면 옮긴 것
        return True
    return any(n[i:i + NOTE_ECHO_MIN] in t for i in range(len(n) - NOTE_ECHO_MIN + 1))


def acceptable_intro(text: str, note: str | None = None) -> bool:
    text = text.strip()
    return 0 < len(text) <= INTRO_MAX and not _FACT_RE.search(text) and not echoes_note(text, note)


def stay_minutes(row: PlaceRow, ai_value: int | None) -> int:
    if isinstance(ai_value, int) and STAY_RANGE[0] <= ai_value <= STAY_RANGE[1]:
        return ai_value
    return row.stay_min or DEFAULT_STAY[row.theme]
