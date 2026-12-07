"""R1 임베딩·MMR(D-056·D-058). 후보 20곳 고르기의 seed 무작위 순서를 '메모 유사도 + 다양성(MMR)' 순서로 바꾼다.

- 장소 벡터: place.embedding(적재 scripts/embed_texts.py, 한 장소 = 한 벡터). 서버는 도시별로 메모리에 두고
  (VectorCache, TTL) 요청마다 DB를 읽지 않는다. 유사도 행렬은 적재 때 한 번 계산(124곳이면 수천 쌍).
- 메모(note): 요청당 1회 query 임베딩(note 있을 때만). 실패하면 메모 없이 진행하고 화면에 안내(D-058 ②).
- MMR 점수 = λ·관련도 + ε·seed잡음 − (1−λ)·(이미 고른 곳과의 최대 유사도). note가 없으면 관련도 0 → 다양성만(D-058 ①).
  벡터 없는 장소는 뒤쪽에 seed 무작위. 벡터가 하나도 없으면 R1 전과 같은 seed 무작위 순서.
- EMBED_MODE: fake(기본, 글자 n-gram 해시 벡터, 네트워크 없음) / live(Voyage, VOYAGE_API_KEY).
"""
import asyncio
import hashlib
import logging
import math
import operator
import random
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

log = logging.getLogger(__name__)

VOYAGE_URL = "https://api.voyageai.com/v1/embeddings"
VOYAGE_MODEL = "voyage-4"   # 2026-12-07 docs.voyageai.com 확인: 기본 1024차원(256·512·2048 선택), 32K 토큰
VOYAGE_DIM = 1024
FAKE_MODEL = "fake-hash-v1"
FAKE_DIM = 256
TEXT_MAX = 1000             # [조정] 장소 임베딩 입력 글자 상한(앞부분만)
THEME_KO = {"sight": "관광지", "food": "맛집", "cafe": "카페"}


def dot(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(map(operator.mul, a, b))  # fsum보다 몇 배 빠르고, 순위 비교에는 이 정밀도로 충분


def normalize(v: Sequence[float]) -> list[float] | None:
    n = math.sqrt(math.fsum(x * x for x in v))
    return [x / n for x in v] if n else None


def place_text(name_ko: str, name_local: str | None, theme: str, area: str | None, body: str | None) -> str:
    """임베딩 입력 문장: 이름(한·현지) · 테마 · 동네 + 소개 글(위키보이지 발췌)."""
    head = " · ".join(x for x in (f"{name_ko} ({name_local})" if name_local and name_local != name_ko else name_ko,
                                   THEME_KO.get(theme, theme), area) if x)
    return (head + ("\n" + " ".join(body.split()) if body else ""))[:TEXT_MAX]


def text_hash(text: str, model: str, dim: int) -> str:
    """입력이 같고 모델·차원이 같으면 다시 임베딩하지 않는다(멱등, 비용 절약)."""
    return hashlib.sha256(f"{model}|{dim}|{text}".encode("utf-8")).hexdigest()


# ---------- 설정 ----------

@dataclass(frozen=True)
class EmbedSettings:
    mode: str = "fake"
    mmr_lambda: float = 0.7   # [조정] 1이면 메모 유사도만, 0이면 다양성만
    mmr_noise: float = 0.05   # [조정] seed 잡음: [다시 추천] 때 같은 20곳만 나오지 않게
    timeout_s: float = 3.0    # note 임베딩 전체(재시도 포함) 시간 예산

    @classmethod
    def from_env(cls, env: Mapping[str, str]) -> "EmbedSettings":
        mode = env.get("EMBED_MODE", "fake")
        if mode not in ("fake", "live"):
            raise ValueError(f"EMBED_MODE must be fake or live, got {mode!r}")

        def num(name: str, default: float) -> float:
            raw = env.get(name)
            value = default if raw in (None, "") else float(raw)  # 숫자가 아니면 ValueError로 시작을 막는다
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be between 0 and 1, got {value}")
            return value

        return cls(mode=mode, mmr_lambda=num("MMR_LAMBDA", cls.mmr_lambda), mmr_noise=num("MMR_NOISE", cls.mmr_noise))


# ---------- 임베딩 공급자 ----------

class EmbedError(Exception):
    def __init__(self, kind: str, retryable: bool) -> None:
        super().__init__(kind)
        self.kind, self.retryable = kind, retryable


class FakeEmbedder:
    """글자 1·2-gram을 sha1로 해시해 부호 붙여 더한 결정적 벡터. 비슷한 글자를 쓰는 문장끼리 가깝다(흐름 확인용)."""
    model = FAKE_MODEL
    real_calls = False

    def __init__(self, dim: int = FAKE_DIM) -> None:
        self.dim = dim

    def _one(self, text: str) -> list[float]:
        s = "".join(text.casefold().split())
        v = [0.0] * self.dim
        for gram in [*s, *(s[i:i + 2] for i in range(len(s) - 1))]:
            h = hashlib.sha1(gram.encode("utf-8")).digest()
            v[int.from_bytes(h[:4], "big") % self.dim] += 1.0 if h[4] & 1 else -1.0
        return normalize(v) or [1.0] + [0.0] * (self.dim - 1)

    def embed_sync(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]

    async def embed(self, texts: Sequence[str], input_type: str) -> tuple[list[list[float]], int]:
        return self.embed_sync(texts), 0


class VoyageEmbedder:
    """Voyage REST(POST /v1/embeddings). input_type: query(메모) / document(장소)."""
    model = VOYAGE_MODEL
    dim = VOYAGE_DIM
    real_calls = True

    def __init__(self, api_key: str, timeout_s: float = 10.0, client=None) -> None:
        import httpx2

        if not api_key:
            raise ValueError("VOYAGE_API_KEY must be set when EMBED_MODE=live")
        self._key = api_key
        self._client = client or httpx2.AsyncClient(timeout=timeout_s)

    async def embed(self, texts: Sequence[str], input_type: str) -> tuple[list[list[float]], int]:
        import httpx2

        try:
            r = await self._client.post(VOYAGE_URL, headers={"Authorization": f"Bearer {self._key}"},
                                        json={"input": list(texts), "model": self.model, "input_type": input_type,
                                              "output_dimension": self.dim})
        except httpx2.TimeoutException as e:
            raise EmbedError("timeout", True) from e
        except httpx2.HTTPError as e:
            raise EmbedError("network", True) from e
        if r.status_code != 200:  # 429·5xx는 한 번 더, 그 밖의 4xx(키·요청 형식)는 다시 해도 같다
            raise EmbedError(f"http_{r.status_code}", r.status_code == 429 or r.status_code >= 500)
        body = r.json()
        data = sorted(body["data"], key=lambda d: d["index"])
        vecs = [d["embedding"] for d in data]
        if len(vecs) != len(texts) or any(len(v) != self.dim for v in vecs):
            raise EmbedError("bad_response", False)
        return vecs, int(body.get("usage", {}).get("total_tokens", 0))


async def embed_note(embedder, note: str, timeout_s: float) -> tuple[list[float] | None, str, int, int]:
    """(정규화한 벡터 또는 None, embed_status, 토큰, 걸린 ms). 시간 예산 안에서 재시도는 1회 이하."""
    t0 = time.monotonic()
    vec, status, tokens = await _embed_note(embedder, note, timeout_s)
    return vec, status, tokens, round((time.monotonic() - t0) * 1000)


async def _embed_note(embedder, note: str, timeout_s: float) -> tuple[list[float] | None, str, int]:
    try:
        async with asyncio.timeout(timeout_s):
            for attempt in (1, 2):
                try:
                    vecs, tokens = await embedder.embed([note], "query")
                    vec = normalize(vecs[0])
                    return (vec, "ok", tokens) if vec else (None, "failed_bad_response", tokens)
                except EmbedError as e:
                    if attempt == 2 or not e.retryable:
                        return None, f"failed_{e.kind}", 0
                    log.warning("메모 임베딩 실패(%s) — 한 번 더", e.kind)
    except TimeoutError:
        return None, "failed_timeout", 0
    except Exception:
        log.exception("메모 임베딩 예외")
        return None, "failed_error", 0
    return None, "failed_error", 0  # 도달하지 않음(형식상)


# ---------- 장소 벡터 색인·캐시 ----------

class VectorIndex:
    """정규화한 장소 벡터 + 쌍별 유사도. 만든 뒤 바꾸지 않는다."""

    def __init__(self, vecs: dict[str, list[float]], sims: dict[str, dict[str, float]]) -> None:
        self.vecs, self._sims = vecs, sims

    @classmethod
    def build(cls, raw: Mapping[str, Sequence[float]]) -> "VectorIndex":
        vecs = {k: n for k, v in raw.items() if (n := normalize(v)) is not None}
        ids = list(vecs)
        sims: dict[str, dict[str, float]] = {k: {} for k in ids}
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                sims[a][b] = sims[b][a] = dot(vecs[a], vecs[b])
        return cls(vecs, sims)

    def __len__(self) -> int:
        return len(self.vecs)

    def __contains__(self, pid: str) -> bool:
        return pid in self.vecs

    def sim(self, a: str, b: str) -> float:
        return 1.0 if a == b else self._sims[a][b]


class VectorCache:
    """도시·모델별 VectorIndex를 TTL 동안 메모리에. 읽기 실패는 빈 색인(다음 요청이 다시 읽음)."""

    FAIL_TTL_S = 30  # 읽기 실패도 잠깐 기억: 장애 중 요청마다 DB를 다시 읽고 오류 로그를 쌓지 않게

    def __init__(self, ttl_s: float = 600) -> None:
        self.ttl_s = ttl_s
        self._items: dict[tuple[str, str], tuple[float, VectorIndex]] = {}  # (만료 시각, 색인)
        self._lock = asyncio.Lock()  # 동시에 들어온 첫 요청들이 색인을 여러 번 만들지 않게

    async def get(self, repo, city: str, model: str) -> VectorIndex:
        key = (city, model)
        async with self._lock:
            hit = self._items.get(key)
            if hit and time.monotonic() < hit[0]:
                return hit[1]
            try:
                idx = await asyncio.to_thread(lambda: VectorIndex.build(repo.place_vectors(city, model)))
                ttl = self.ttl_s
            except Exception:
                log.error("장소 벡터 읽기 실패 — 벡터 없이(무작위 순서) 진행", exc_info=True)
                idx, ttl = VectorIndex.build({}), self.FAIL_TTL_S
            self._items[key] = (time.monotonic() + ttl, idx)
            return idx


# ---------- MMR ----------

def mmr_order(pool_ids: Sequence[str], index: VectorIndex, note_vec: Sequence[float] | None, *,
              lam: float, noise: float, rng: random.Random) -> list[str]:
    """풀 전체를 MMR 순서로 줄 세운다. 벡터 없는 곳은 뒤에 seed 무작위."""
    with_vec = [p for p in pool_ids if p in index]
    rest = [p for p in pool_ids if p not in index]
    base = {p: lam * (dot(note_vec, index.vecs[p]) if note_vec else 0.0) + noise * rng.random() for p in with_vec}
    rng.shuffle(rest)
    penalty: dict[str, float | None] = dict.fromkeys(with_vec)  # None = 아직 고른 곳 없음 → 감점 0
    order: list[str] = []
    while penalty:
        pick = max(penalty, key=lambda p: base[p] - (1 - lam) * (penalty[p] or 0.0))
        order.append(pick)
        del penalty[pick]
        for p, cur in penalty.items():
            s = index.sim(pick, p)
            penalty[p] = s if cur is None else max(cur, s)
    return order + rest
