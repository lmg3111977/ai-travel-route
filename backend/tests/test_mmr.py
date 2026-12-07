"""R1 순수 함수 시험: 코사인·MMR 순서·설정 범위·가짜 임베딩·후보 몫 보존. DB·네트워크 없음."""
import asyncio
import random
from collections import Counter

import pytest

from app import embed, recommend
from app.repo import FixtureRepository
from tests.test_pipeline import FIXTURE, req


def unit(*xs):
    return embed.normalize(list(xs))


# ---------- 코사인·정규화 ----------

def test_cosine_of_normalized_vectors():
    a, b = unit(1, 0), unit(1, 1)
    assert embed.dot(a, a) == pytest.approx(1.0)
    assert embed.dot(a, b) == pytest.approx(2 ** -0.5)
    assert embed.normalize([0.0, 0.0]) is None  # 길이 0 벡터는 쓰지 않는다


# ---------- MMR 순서 ----------

def index_of(vectors: dict) -> embed.VectorIndex:
    return embed.VectorIndex.build(vectors)


VEC = {"a": unit(1, 0, 0), "a2": unit(0.99, 0.1, 0), "b": unit(0, 1, 0), "c": unit(0, 0, 1)}


def test_lambda_one_orders_by_relevance():
    order = embed.mmr_order(list(VEC), index_of(VEC), unit(1, 0.2, 0), lam=1.0, noise=0.0, rng=random.Random(1))
    assert order[:2] == ["a", "a2"] or order[:2] == ["a2", "a"]
    assert order.index("b") < order.index("c")


def test_mmr_pushes_near_duplicate_back():
    """λ=0.5: a를 고른 뒤 a와 거의 같은 a2보다 다른 b가 먼저(다양성)."""
    order = embed.mmr_order(list(VEC), index_of(VEC), unit(1, 0.3, 0), lam=0.5, noise=0.0, rng=random.Random(1))
    first, twin = ("a", "a2") if order[0] == "a" else ("a2", "a")
    assert order[0] == first and order.index("b") < order.index(twin)


def test_no_note_is_diversity_only():
    """D-058 ①: note가 없으면 첫 곳은 seed 잡음으로, 그 뒤는 이미 고른 곳과 먼 순."""
    order = embed.mmr_order(list(VEC), index_of(VEC), None, lam=0.7, noise=0.05, rng=random.Random(3))
    first_two = set(order[:2])
    assert not {"a", "a2"} <= first_two  # 거의 같은 둘이 나란히 앞에 오지 않는다
    assert sorted(order) == sorted(VEC)


def test_same_seed_same_order_and_seed_changes_order():
    many = {f"p{i}": embed.FakeEmbedder().embed_sync([f"장소 {i} 테마 {i % 5}"])[0] for i in range(30)}
    idx = index_of(many)
    a = embed.mmr_order(list(many), idx, None, lam=0.7, noise=0.05, rng=random.Random(1))
    b = embed.mmr_order(list(many), idx, None, lam=0.7, noise=0.05, rng=random.Random(1))
    c = embed.mmr_order(list(many), idx, None, lam=0.7, noise=0.05, rng=random.Random(2))
    assert a == b and a != c


def test_places_without_vector_go_last_in_random_order():
    pool = ["x1", "a", "x2", "b", "x3"]
    order = embed.mmr_order(pool, index_of(VEC), unit(1, 0, 0), lam=0.7, noise=0.0, rng=random.Random(5))
    assert set(order[:2]) == {"a", "b"} and set(order[2:]) == {"x1", "x2", "x3"}


def test_empty_index_equals_old_seed_shuffle():
    """벡터가 하나도 없으면(적재 전·실패) R1 전과 같은 seed 무작위 순서."""
    pool = [f"p{i}" for i in range(20)]
    old = list(pool)
    random.Random(9).shuffle(old)
    assert embed.mmr_order(pool, embed.VectorIndex.build({}), None, lam=0.7, noise=0.05,
                           rng=random.Random(9)) == old


# ---------- 설정(환경변수, 시작 때 범위 검증) ----------

def test_settings_defaults_and_env():
    s = embed.EmbedSettings.from_env({})
    assert s.mode == "fake" and 0 <= s.mmr_lambda <= 1 and 0 <= s.mmr_noise <= 1
    s2 = embed.EmbedSettings.from_env({"MMR_LAMBDA": "0.5", "MMR_NOISE": "0", "EMBED_MODE": "live"})
    assert (s2.mmr_lambda, s2.mmr_noise, s2.mode) == (0.5, 0.0, "live")


@pytest.mark.parametrize("env", [{"MMR_LAMBDA": "1.5"}, {"MMR_LAMBDA": "-0.1"}, {"MMR_NOISE": "2"},
                                 {"MMR_LAMBDA": "abc"}, {"EMBED_MODE": "real"}])
def test_settings_out_of_range_refused(env):
    with pytest.raises(ValueError):
        embed.EmbedSettings.from_env(env)


# ---------- 가짜 임베딩 ----------

def test_fake_embedder_is_deterministic_and_similar_text_is_closer():
    fe = embed.FakeEmbedder()
    v1, v2, v3, again = fe.embed_sync(["야경이 예쁜 전망대", "야경 전망대", "라멘 맛집", "야경이 예쁜 전망대"])
    assert v1 == again and len(v1) == fe.dim
    assert embed.dot(v1, v2) > embed.dot(v1, v3)


def test_place_text_and_hash_change_with_input():
    t = embed.place_text("오사카성", "大阪城", "sight", "주오구", "Castle " * 400)
    assert t.startswith("오사카성 (大阪城) · 관광지 · 주오구")
    assert len(t) <= embed.TEXT_MAX
    assert embed.text_hash(t, "voyage-4", 1024) != embed.text_hash(t, "voyage-4", 512)
    assert embed.text_hash(t, "voyage-4", 1024) == embed.text_hash(t, "voyage-4", 1024)


# ---------- 후보 고르기: MMR 순서를 넣어도 몫·필터는 하드 제약 ----------

def fixture_pool(r):
    repo = FixtureRepository(FIXTURE)
    city = repo.cities()[0]
    return repo, recommend.filter_places(repo.places("osaka"), r, city)


def mix(cands):
    return Counter((c.theme, c.lesser_known) for c in cands)


@pytest.mark.parametrize("level", ["low", "mid", "high"])
@pytest.mark.parametrize("note", [None, "야경이 예쁜 곳", "디저트 카페"])
def test_quotas_same_with_mmr_order_as_with_random(level, note):
    """테마 칸·덜 알려진 곳 몫은 순서와 무관: 덜 알려진 곳 수가 무작위 후보와 같고, 칸마다 (칸 크기, 있는 수) 중 작은 쪽 이상.
    (모자란 칸을 다른 테마로 채우는 분배는 R1 전에도 순서(seed)에 따라 달랐다)"""
    r = req(lesser_known=level, note=note)
    repo, pool = fixture_pool(r)
    fe = embed.FakeEmbedder()
    idx = embed.VectorIndex.build(repo.place_vectors("osaka", fe.model))
    note_vec = fe.embed_sync([note])[0] if note else None
    ranked_ids = embed.mmr_order([p.id for p in pool], idx, note_vec, lam=0.7, noise=0.05, rng=random.Random(4))
    by_id = {p.id: p for p in pool}
    mmr = recommend.select_candidates([by_id[i] for i in ranked_ids], r, random.Random(4), preordered=True)
    rnd = recommend.select_candidates(pool, r, random.Random(4))
    assert len(mmr) == len(rnd)
    assert sum(c.lesser_known for c in mmr) == sum(c.lesser_known for c in rnd)
    avail = mix(pool)
    quota = recommend.LESSER_KNOWN_QUOTA[level]
    for is_lk, size in ((True, quota), (False, recommend.CANDIDATE_COUNT - quota)):
        for theme, n in zip(r.themes, recommend._split(size, len(r.themes))):
            assert mix(mmr)[(theme, is_lk)] >= min(n, avail[(theme, is_lk)])
    assert len({c.id for c in mmr}) == len(mmr) and {c.id for c in mmr} <= set(by_id)


def test_preordered_keeps_given_order_inside_slots():
    r = req(themes=["sight"], lesser_known="low")
    _, pool = fixture_pool(r)
    rev = list(reversed(pool))
    cands = recommend.select_candidates(rev, r, random.Random(0), preordered=True)
    lk = [c for c in cands if c.lesser_known]
    assert lk == [p for p in rev if p.lesser_known][:len(lk)]


def test_fixture_repo_gives_fake_vectors_only_for_fake_model():
    repo = FixtureRepository(FIXTURE)
    vecs = repo.place_vectors("osaka", embed.FAKE_MODEL)
    assert len(vecs) == len(repo.places("osaka"))
    assert repo.place_vectors("osaka", "voyage-4") == {}


def test_vector_cache_reads_repo_once_within_ttl():
    class Repo:
        calls = 0

        def place_vectors(self, city, model):
            Repo.calls += 1
            return {"a": [1.0, 0.0]}

    cache = embed.VectorCache(ttl_s=60)
    for _ in range(3):
        idx = asyncio.run(cache.get(Repo(), "osaka", "m"))
    assert Repo.calls == 1 and "a" in idx


def test_vector_cache_read_failure_gives_empty_index():
    class Broken:
        def place_vectors(self, city, model):
            raise RuntimeError("db down")

    idx = asyncio.run(embed.VectorCache(ttl_s=60).get(Broken(), "osaka", "m"))
    assert len(idx) == 0


def test_vector_cache_remembers_failure_briefly():
    """장애 중 요청마다 DB를 다시 읽지 않는다(FAIL_TTL_S 동안)."""
    class Broken:
        calls = 0

        def place_vectors(self, city, model):
            Broken.calls += 1
            raise RuntimeError("db down")

    cache = embed.VectorCache(ttl_s=60)
    for _ in range(3):
        asyncio.run(cache.get(Broken(), "osaka", "m"))
    assert Broken.calls == 1
