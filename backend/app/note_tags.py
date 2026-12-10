"""D-080 입력 문장 반영 태그(done.applied_note_tags). 4_설계 정본 "1차 추천 규칙" PS ④.

note가 있을 때만 만든다(없으면 빈 목록). 추가 LLM 호출 없음:
- 서버 태그(먼저): 서버 코드가 문장 단서로 실제로 바꾼 것만 — 문장 출발지·숙소·near 지역이 출발점이 됨("난바 출발"·
  "난바 숙소 기준"·"난바 중심"), 문장 범위가 컨트롤 기본값을 바꿈("한 동네 위주"·"멀어도 괜찮아요"), 문장·hints가 걷기 적게를
  켬("걷기 적게"), 문장의 꼭 갈 곳이 루트에 들어감("오사카성 포함", 여럿이면 "오사카성 외 1곳 포함"). 컨트롤로 이미 그 값이면 문장이 바꾼 것이 아니라 넣지 않는다.
- AI 태그(뒤): 채점 호출 hints.tags. 사용자 입력에서 나온 글이라 정리·주입 방어(clean_llm_tags)를 거치고, 출발·범위·걷기·꼭 갈
  곳 항목은 서버가 실제 적용 여부로 판단하므로 버린다(적용 안 된 것을 반영된 것처럼 보이지 않게). 합계 MAX_TAGS개.
AI 없는 대체(hints 없음)는 서버 태그만. rec_log에는 개수(meta.note_hints.tag_count)만 남긴다.
"""
import re
import unicodedata
from collections.abc import Sequence

MAX_TAGS = 5
TAG_MAX_LEN = 16  # 프롬프트는 12자 이하를 요청, 조금 넘친 것은 허용
RANGE_TAG = {"near": "한 동네 위주", "far": "멀어도 괜찮아요"}
WALK_TAG = "걷기 적게"

_URL = re.compile(r"(?:https?://|www\.)\S*", re.I)
# 주입·지시 문구(R3와 같은 방향): 4자 이상 영문 낱말(USJ 같은 짧은 약어는 허용), 지시·규칙 관련 한국어, 꺾쇠·중괄호
_BAD = re.compile(r"[A-Za-z]{4,}|지시|무시|프롬프트|시스템|규칙|명령|[<>{}\[\]]")
# 서버가 판단하는 항목(AI 태그에서 버림): 출발·숙소, 이동 범위, 걷기, 꼭 갈 곳. 활용형까지 줄기로 잡되 흔한 다른 뜻은 뺀다
# ("멀미"·"꼭대기"·"호텔 조식"은 남김)
_SERVER_KIND = re.compile(r"출발|시작|숙소|호텔(?!\s?(?:조식|뷔페|라운지|수영장))|근처|동네|위주|근교|멀(?!미)|넓게"
                          r"|걷|걸어|걸을|걸으|도보|뚜벅|꼭(?!대기|지)|필수|반드시|포함")
START_TAG = {"note_start": "{} 출발", "note_lodging": "{} 숙소 기준", "note_area": "{} 중심"}  # recommend.Start.source별


def _clean(raw: str) -> str:
    s = "".join(" " if unicodedata.category(ch) == "Cc" else ch for ch in raw if unicodedata.category(ch) != "Cf")
    return re.sub(r"\s+", " ", _URL.sub(" ", s)).strip()


def _key(tag: str) -> str:
    return tag.replace(" ", "")


def clean_llm_tags(raw: Sequence[object]) -> list[str]:
    """hints.tags → 표시해도 되는 짧은 구(제어문자·URL·공백 정리, 빈 것·너무 긴 것·주입 문구 제외, 중복 제거)."""
    out: list[str] = []
    for t in raw:
        if not isinstance(t, str) or _URL.search(t):  # URL이 섞인 태그는 통째로 버린다
            continue
        t = _clean(t)
        if 0 < len(t) <= TAG_MAX_LEN and not _BAD.search(t) and _key(t) not in map(_key, out):
            out.append(t)
    return out


def merge(server: Sequence[str], llm_tags: Sequence[str], must_names: Sequence[str] = ()) -> list[str]:
    """서버 태그 먼저, 그다음 서버 판단 항목·서버 태그(와 한 태그로 묶인 꼭 갈 곳 이름)와 겹치는 것을 뺀 AI 태그
    (AI 태그끼리는 같은 것만 뺌), 합계 MAX_TAGS개."""
    out = list(dict.fromkeys(server))
    keys = [_key(s) for s in [*out, *must_names]]
    out += [t for t in clean_llm_tags(llm_tags)
            if not _SERVER_KIND.search(t) and not any(_key(t) in k or k in _key(t) for k in keys)]
    return out[:MAX_TAGS]


def server_tags(*, start: tuple[str, str] | None, range_code: str | None, less_walking: bool,
                must_names: Sequence[str]) -> list[str]:
    """서버가 문장 단서로 실제로 바꾼 것(호출한 쪽이 컨트롤과 비교해 넘긴다). start = (이름, Start.source).
    꼭 갈 곳은 한 태그로(여럿이면 "첫 곳 외 n곳") 묶어 서버 태그가 최대 4개 — 5개 상한에 잘리지 않게."""
    must = (f"{must_names[0]} 포함" if len(must_names) == 1
            else f"{must_names[0]} 외 {len(must_names) - 1}곳 포함" if must_names else None)
    return [*([START_TAG[start[1]].format(start[0])] if start else []),
            *([RANGE_TAG[range_code]] if range_code in RANGE_TAG else []),
            *([WALK_TAG] if less_walking else []),
            *([must] if must else [])]
