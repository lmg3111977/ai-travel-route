"""R1 파이프라인 연결 시험: 메모 임베딩 있음·없음·실패·벡터 없음 경로와 embed_status·done.note_unused. 네트워크·DB 없음."""
import asyncio

from app import embed
from app.repo import FixtureRepository
from tests.test_pipeline import FIXTURE, req, run, services


class CountingEmbedder(embed.FakeEmbedder):
    def __init__(self, fail: list | None = None, delay_s: float = 0.0):
        super().__init__()
        self.calls, self.fail, self.delay_s = 0, list(fail or []), delay_s

    async def embed(self, texts, input_type):
        self.calls += 1
        assert input_type == "query"
        if self.delay_s:
            await asyncio.sleep(self.delay_s)
        if self.fail:
            raise self.fail.pop(0)
        return self.embed_sync(texts), 7


def svc_with(embedder=None, repo=None, timeout_s=3.0):
    svc = services(repo=repo)
    svc.embedder = embedder or CountingEmbedder()
    svc.embed_settings = embed.EmbedSettings(timeout_s=timeout_s)
    return svc


def finish(events, svc):
    done = [e for e in events if e.type == "done"]
    assert done, [e.type for e in events]
    return done[0], svc.repo.rec_logs[-1]["meta"]


def test_note_is_embedded_once_and_applied():
    emb = CountingEmbedder()
    svc = svc_with(emb)
    done, meta = finish(run(req(note="야경이 예쁜 곳"), svc), svc)
    assert emb.calls == 1 and meta["embed_status"] == "ok" and meta["embed_tokens"] == 7
    assert done.note_unused is False
    assert "note" not in svc.repo.rec_logs[-1]["conditions"]  # 원문은 여전히 남기지 않는다


def test_no_note_no_embedding_call():
    emb = CountingEmbedder()
    svc = svc_with(emb)
    done, meta = finish(run(req(), svc), svc)
    assert emb.calls == 0 and meta["embed_status"] == "no_note" and done.note_unused is False


def test_retryable_failure_retried_once_then_continue_without_note():
    err = embed.EmbedError("http_503", True)
    emb = CountingEmbedder(fail=[err, err])
    svc = svc_with(emb)
    done, meta = finish(run(req(note="디저트"), svc), svc)
    assert emb.calls == 2 and meta["embed_status"] == "failed_http_503"
    assert done.note_unused is True  # D-058 ②: 화면 안내 신호


def test_retry_success_counts_as_ok():
    emb = CountingEmbedder(fail=[embed.EmbedError("timeout", True)])
    svc = svc_with(emb)
    done, meta = finish(run(req(note="디저트"), svc), svc)
    assert emb.calls == 2 and meta["embed_status"] == "ok" and done.note_unused is False


def test_non_retryable_failure_not_retried():
    emb = CountingEmbedder(fail=[embed.EmbedError("http_401", False)])
    svc = svc_with(emb)
    done, meta = finish(run(req(note="디저트"), svc), svc)
    assert emb.calls == 1 and meta["embed_status"] == "failed_http_401" and done.note_unused is True


def test_slow_embedding_times_out_and_route_still_done():
    svc = svc_with(CountingEmbedder(delay_s=1.0), timeout_s=0.05)
    done, meta = finish(run(req(note="디저트"), svc), svc)
    assert meta["embed_status"] == "failed_timeout" and done.note_unused is True


def test_no_place_vectors_skips_call_and_flags_note():
    class NoVectors(FixtureRepository):
        def place_vectors(self, city, model):
            return {}

    emb = CountingEmbedder()
    svc = svc_with(emb, repo=NoVectors(FIXTURE))
    done, meta = finish(run(req(note="디저트"), svc), svc)
    assert emb.calls == 0 and meta["embed_status"] == "no_vectors" and done.note_unused is True


def test_no_vectors_without_note_keeps_old_seed_candidates():
    """벡터가 없으면 R1 전과 같은 seed 무작위 후보(되돌림 경로)."""
    class NoVectors(FixtureRepository):
        def place_vectors(self, city, model):
            return {}

    import random

    from app import recommend
    svc = svc_with(repo=NoVectors(FIXTURE))
    finish(run(req(seed=11), svc), svc)
    repo = FixtureRepository(FIXTURE)
    code = svc.repo.rec_logs[-1]["result"]["limits"]["start_point"]  # P4: 서버가 고른 출발점
    start = recommend.start_point(code, repo.cities()[0]).point
    pool = recommend.filter_places(repo.places("osaka"), req(seed=11), start)
    old = recommend.select_candidates(pool, req(seed=11), random.Random(11))
    assert svc.repo.rec_logs[-1]["candidate_ids"] == [r.id for r in old]


# ---------- Voyage 호출부(가짜 전송, 네트워크 없음) ----------

def voyage(handler):
    import httpx2
    return embed.VoyageEmbedder("test-key", client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)))


def test_voyage_request_shape_and_response():
    import json as _json

    import httpx2
    seen = {}

    def handler(request):
        seen["auth"] = request.headers["authorization"]
        seen["body"] = _json.loads(request.content)
        return httpx2.Response(200, json={"data": [{"index": 0, "embedding": [0.5] * 1024}],
                                          "usage": {"total_tokens": 9}})

    vecs, tokens = asyncio.run(voyage(handler).embed(["야경"], "query"))
    assert seen["auth"] == "Bearer test-key"
    assert seen["body"] == {"input": ["야경"], "model": "voyage-4", "input_type": "query", "output_dimension": 1024}
    assert len(vecs[0]) == 1024 and tokens == 9


def test_voyage_errors_are_classified():
    import httpx2

    def status(code):
        return lambda request: httpx2.Response(code, json={"detail": "x"})

    def boom(request):
        raise httpx2.ReadTimeout("slow", request=request)

    for handler, kind, retry in ((status(429), "http_429", True), (status(503), "http_503", True),
                                 (status(401), "http_401", False), (boom, "timeout", True)):
        try:
            asyncio.run(voyage(handler).embed(["x"], "query"))
        except embed.EmbedError as e:
            assert (e.kind, e.retryable) == (kind, retry)
        else:
            raise AssertionError(kind)


def test_voyage_wrong_dimension_is_bad_response():
    import httpx2
    handler = lambda request: httpx2.Response(200, json={"data": [{"index": 0, "embedding": [0.1] * 8}]})  # noqa: E731
    try:
        asyncio.run(voyage(handler).embed(["x"], "query"))
    except embed.EmbedError as e:
        assert e.kind == "bad_response" and not e.retryable
    else:
        raise AssertionError("bad_response")
