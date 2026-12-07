"""장소 이름 비교(S2b 매칭·구글 짝 확인 공용). 0~100점.

이름마다 정규화한 원문 + (일본어면) cutlet 로마자를 만들고, 두 이름 묶음의 모든 쌍 중 최고 점수를 쓴다.
점수 = max(ratio, token_sort_ratio). token_set·partial 계열은 "Osaka" ⊂ "Osaka Castle"을 100점으로 봐서 쓰지 않는다.
"""
import re
import unicodedata
from functools import lru_cache

from rapidfuzz import fuzz

from ingest_common import has_japanese

_PUNCT = re.compile(r"[\s\-‐–—・･·,.、。'’\"()（）\[\]「」『』/&!！?？:：~〜]+")
_LONG = (("ou", "o"), ("oo", "o"), ("uu", "u"), ("ō", "o"), ("ū", "u"))


@lru_cache(maxsize=1)
def _katsu():
    import cutlet

    return cutlet.Cutlet()


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    return " ".join(_PUNCT.sub(" ", text).split())


@lru_cache(maxsize=4096)
def variants(name: str) -> tuple[str, ...]:
    out = [normalize(name)]
    if has_japanese(name):
        roma = normalize(_katsu().romaji(name))
        for a, b in _LONG:
            roma = roma.replace(a, b)
        out.append(roma)
    return tuple(v for v in out if v)


def _fold(v: str) -> str:
    for a, b in _LONG:
        v = v.replace(a, b)
    return v


def name_score(names_a, names_b) -> float:
    best = 0.0
    for a in filter(None, names_a):
        for b in filter(None, names_b):
            for va in variants(a):
                for vb in variants(b):
                    va2, vb2 = _fold(va), _fold(vb)
                    best = max(best, fuzz.ratio(va2, vb2), fuzz.token_sort_ratio(va2, vb2))
    return best
