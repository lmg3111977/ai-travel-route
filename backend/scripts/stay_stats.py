"""일정표 행 → 우리 장소 매칭 → 장소별 체류 시간 통계(명시 체류·다음 일정까지 간격)."""
import json
import re
import statistics
from pathlib import Path

from ingest_common import BACKEND
from name_match import name_score, normalize

FIXTURE = BACKEND / "app" / "fixtures" / "osaka_places.json"
MIN_STAY, MAX_STAY = 10, 300
COVER = 0.6  # 부분 일치는 이름이 글의 60% 이상을 덮을 때만("도톤보리 ○○ 타코야키" ≠ 도톤보리)
FUZZY_MIN, FUZZY_MARGIN = 92, 8


def load_places(path: Path = FIXTURE) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return [{k: p.get(k) for k in ("id", "name_ko", "name_ja", "name_en")} for p in data["places"]]


def load_places_db() -> list[dict]:
    """활성 장소 읽기 전용."""
    from app.db import connect

    with connect() as conn:
        rows = conn.execute("SELECT id, name_ko, name_ja, name_en FROM place WHERE active ORDER BY id").fetchall()
    return [dict(zip(("id", "name_ko", "name_ja", "name_en"), r)) for r in rows]


def _compact(text: str) -> str:
    return normalize(text or "").replace(" ", "")


_SEG_SPLIT = re.compile(r"[&/·,+()（）\[\]]|\s-\s")
# 낱말일 때만 지움('대관람차'의 '관람'은 그대로)
_ACTIVITY = re.compile(r"(?<!\S)(?:구경|산책|쇼핑|관람|야경|이동|도착|출발|방문|투어|타기|탑승|체험|점심|저녁|아침|식사|먹기|복귀|보기)"
                       r"(?!\S)")
# 조각 뒤에 이 꼬리만 붙은 이름은 같은 곳("센니치마에 도구야스지" = …상점가). '카페·스시' 같은 가게 꼬리는 제외
_PLACE_TAIL = ("상점가", "공원", "시장", "거리", "골목", "신사", "타워", "빌딩", "전망대", "정원", "박물관", "미술관", "商店街", "公園", "市場")


def _match_segment(seg: str, places: list[dict]):
    """조각 하나: ① 이름이 조각에 들어 있고 조각의 60% 이상을 덮으면 가장 긴 이름
    ② 아니면 이름이 '조각(3자 이상) + 장소 꼬리(상점가·공원 …)'인 장소가 하나뿐이면 그 장소
    ③ 아니면 name_score 최고점이 92 이상이고 2위보다 8점 이상 높을 때 ④ 아니면 None."""
    text = _compact(seg)
    best, best_len, partial = None, 0, set()
    for p in places:
        for name in (p.get("name_ko"), p.get("name_ja")):
            n = _compact(name)
            if len(n) < 2:
                continue
            if n in text and len(n) >= COVER * len(text) and len(n) > best_len:
                best, best_len = p["id"], len(n)
            elif len(text) >= 3 and n.startswith(text) and n[len(text):] in _PLACE_TAIL:
                partial.add(p["id"])
    if best:
        return best
    if partial:
        return partial.pop() if len(partial) == 1 else None
    scored = sorted(((name_score([seg], [p.get("name_ko"), p.get("name_ja"), p.get("name_en")]), p["id"])
                     for p in places), reverse=True)
    if not scored or scored[0][0] < FUZZY_MIN:
        return None
    if len(scored) > 1 and scored[0][0] - scored[1][0] < FUZZY_MARGIN:
        return None
    return scored[0][1]


def match_place(place_text: str, places: list[dict]):
    """일정 줄을 &·/·괄호 등으로 나누고 활동어(구경·산책 …)를 뺀 조각마다 매칭한다.
    서로 다른 장소가 둘 이상 걸리면 어느 쪽 체류인지 모르므로 None. '→'가 있으면 이동 줄이라 None."""
    if "→" in (place_text or ""):
        return None
    found = set()
    text = re.sub(r"[(（\[][^)）\]]*[)）\]]", " ", place_text or "")  # 괄호 속은 메모('도톤보리 근처'·'도보 10분')
    for seg in _SEG_SPLIT.split(text):
        seg = re.sub(r"\s+", " ", _ACTIVITY.sub(" ", seg)).strip()
        if _compact(seg):
            hit = _match_segment(seg, places)
            if hit:
                found.add(hit)
    return found.pop() if len(found) == 1 else None


def day_numbers(starts: list) -> list[int]:
    """시작 시각이 앞 줄(시각 있는 줄)보다 이르면 다음 날. 시각 없는 줄은 앞 줄과 같은 날."""
    day, prev, out = 1, None, []
    for s in starts:
        if s is not None:
            if prev is not None and s < prev:
                day += 1
            prev = s
        out.append(day)
    return out


def samples_from_rows(rows: list[dict]) -> list[dict]:
    """rows(place_id 채움, 순서대로) → 표본. 끝 시각이 있으면 명시 체류, 없으면 바로 다음 줄(매칭 여부 무관,
    같은 날) 시작까지 간격(이동 포함). 다음 줄에 시각이 없으면 간격 없음. 10~300분만 남긴다."""
    days = day_numbers([r.get("start_min") for r in rows])
    out = []
    for i, r in enumerate(rows):
        if not r.get("place_id") or r.get("start_min") is None:
            continue
        if r.get("end_min") is not None:
            minutes, kind = r["end_min"] - r["start_min"], "explicit"
        elif i + 1 < len(rows) and rows[i + 1].get("start_min") is not None and days[i + 1] == days[i]:
            minutes, kind = rows[i + 1]["start_min"] - r["start_min"], "gap"
        else:
            continue
        if MIN_STAY <= minutes <= MAX_STAY:
            out.append({"place_id": r["place_id"], "minutes": minutes, "kind": kind})
    return out


def _quartiles(v: list) -> dict:
    if not v:
        return {"n": 0, "p25": None, "p50": None, "p75": None}
    q = statistics.quantiles(v, n=4, method="inclusive") if len(v) > 1 else [v[0]] * 3
    return {"n": len(v), "p25": q[0], "p50": q[1], "p75": q[2]}


def aggregate(posts_samples, places: list[dict]) -> dict:
    """[(글 키, 표본들)] → 장소별 {name_ko, n_posts, explicit·gap{n,p25,p50,p75}, by_source{text,image}}.
    글·장소·종류마다 첫 표본만 쓴다. 표본의 source가 없으면 text로 센다."""
    names = {p["id"]: p.get("name_ko") for p in places}
    per: dict[str, dict] = {}
    for post, samples in posts_samples:
        seen = set()
        for s in samples:
            key = (s["place_id"], s["kind"])
            if key in seen:
                continue
            seen.add(key)
            d = per.setdefault(s["place_id"], {"posts": set(), "explicit": [], "gap": [],
                                               "by_source": {"text": 0, "image": 0}})
            d["posts"].add(post)
            d[s["kind"]].append(s["minutes"])
            d["by_source"][s.get("source", "text")] += 1
    return {pid: {"name_ko": names.get(pid), "n_posts": len(d["posts"]), "explicit": _quartiles(d["explicit"]),
                  "gap": _quartiles(d["gap"]), "by_source": d["by_source"]}
            for pid, d in sorted(per.items())}
