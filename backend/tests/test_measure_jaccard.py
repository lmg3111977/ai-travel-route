import importlib.util
import socket
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "measure_jaccard.py"


@pytest.fixture
def mj():
    sys.path.insert(0, str(SCRIPT.parent))
    spec = importlib.util.spec_from_file_location("measure_jaccard", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("가짜 모드에서 네트워크를 쓰면 안 된다")
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)


def test_jaccard(mj):
    assert mj.jaccard({"a", "b"}, {"a", "b"}) == 1
    assert mj.jaccard({"a", "b"}, {"b", "c"}) == pytest.approx(1 / 3)
    assert mj.jaccard(set(), set()) == 0


def test_plan_has_five_same_pairs_and_three_different_pairs(mj):
    runs, same_pairs, diff_pairs = mj.plan_runs(20)
    assert len(runs) == 20
    assert len(same_pairs) == 5 and len(diff_pairs) == 3
    for a, b in same_pairs:
        assert runs[a] == runs[b]
    for a, b in diff_pairs:
        assert runs[a] != runs[b]
    assert any(c["lesser_known"] == "high" for c in runs)


def test_fake_mode_reports_without_network(mj, no_network, capsys):
    assert mj.main(["--total", "12"]) == 0
    out = capsys.readouterr().out
    for label in ("같은 조건 Jaccard 평균", "다른 조건 Jaccard", "지어낸 ID", "AI 대체", "첫 place",
                  "community_pick 비율", "Claude 호출"):
        assert label in out
    assert "가짜" in out and "판정: 통과" in out


def test_call_budget_stops_runs(mj, no_network, capsys):
    assert mj.main(["--total", "12", "--max-calls", "3"]) == 1  # 유효 쌍이 모자라 미달
    out = capsys.readouterr().out
    assert "호출 상한" in out and "판정: 미달" in out


# --- .env 파서 단일화(실제 .env는 열지 않는다: db.ENV_FILE을 임시 파일로 바꾼다) ---

def _load(name):
    path = SCRIPT.parent / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def bom_env(tmp_path, monkeypatch):
    from app import db
    path = tmp_path / ".env"
    path.write_text("DATABASE_URL=postgres://x\nFOO=bar\n", encoding="utf-8-sig")
    monkeypatch.setattr(db, "ENV_FILE", path)
    for k in ("DATABASE_URL", "FOO", "NOPE_KEY"):
        monkeypatch.delenv(k, raising=False)
    return path


def test_env_parsers_agree_on_bom_file(mj, bom_env, tmp_path):
    from app import db
    sys.path.insert(0, str(SCRIPT.parent))
    ic, mfp = _load("ingest_common"), _load("measure_first_pick")
    assert db.env_file_value("DATABASE_URL") == "postgres://x"
    assert db.database_url() == "postgres://x"
    assert ic.env_value("DATABASE_URL") == "postgres://x"
    assert mj.env_value("DATABASE_URL") == "postgres://x"
    assert mj.env_value("FOO") == "bar"
    key_file = tmp_path / "key.env"
    key_file.write_text("ANTHROPIC_API_KEY=sk-test\nX=1\n", encoding="utf-8-sig")
    assert mfp.read_key_from_env_file(key_file) == "sk-test"
    assert mfp.read_key_from_env_file(tmp_path / "missing.env") is None


def test_env_parsers_missing_key(mj, bom_env, monkeypatch):
    from app import db
    sys.path.insert(0, str(SCRIPT.parent))
    ic = _load("ingest_common")
    with pytest.raises(RuntimeError):
        ic.env_value("NOPE_KEY")
    assert mj.env_value("NOPE_KEY") is None
    bom_env.write_text("FOO=bar\n", encoding="utf-8")
    with pytest.raises(RuntimeError):
        db.database_url()


# --- CountingLLM·run_all 예산 ---

def test_counting_llm_keeps_usage_on_failure(mj):
    import asyncio

    class Boom:
        last_usage = None

        async def stream(self, model, system, user):
            self.last_usage = {"input_tokens": 5, "output_tokens": 1}
            yield "x"
            raise RuntimeError("끊김")

    inner = Boom()
    counting = mj.CountingLLM(inner, max_calls=5)

    async def go():
        async for _ in counting.stream("m", "s", "u"):
            pass

    with pytest.raises(RuntimeError):
        asyncio.run(go())
    assert counting.last_usage == inner.last_usage


def test_counting_llm_partial_usage_reaches_rec_tokens(mj):
    """끊긴 스트림의 사용량(last_usage_partial)이 감싼 CountingLLM을 거쳐 rec 토큰에 더해진다."""
    import asyncio

    class Cut:
        last_usage, last_usage_partial = None, False

        async def stream(self, model, system, user):
            self.last_usage = {"input_tokens": 700, "output_tokens": 3}
            self.last_usage_partial = True
            yield "{"
            raise RuntimeError("끊김")

    svc, counting, recording = mj.build(False, max_calls=5)
    counting.inner = Cut()
    cond = mj.plan_runs(1)[0][0]

    async def go():
        async for _ in mj.pipeline.run_route(mj.RouteRequest(**cond, seed=0), svc, is_test=True):
            pass

    asyncio.run(go())
    assert counting.last_usage_partial is True
    rec = recording.recs[-1]
    assert rec["meta"]["tokens_partial"] is True
    assert rec["tokens"]["input_tokens"] >= 700  # 끊긴 시도마다 700씩 더해진다


def test_run_all_reserves_retry_calls(mj, monkeypatch):
    import asyncio

    class Svc:
        class repo:
            recs = []

    counting = mj.CountingLLM(None, max_calls=3)

    async def fake_run_route(req, svc, is_test):
        counting.calls += 2  # 검증 재시도까지 2회
        svc.repo.recs.append({"seed": req.seed})
        yield "done"

    monkeypatch.setattr(mj.pipeline, "run_route", fake_run_route)
    conds = [mj.BASE] * 3
    recs, stopped = asyncio.run(mj.run_all(Svc(), counting, conds))
    assert len(recs) == 1 and stopped is True


# --- --live는 --live-embed 필수 ---

def test_live_requires_live_embed(mj, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("만들면 안 된다")
    monkeypatch.setattr(mj.llm, "AnthropicLLM", boom)
    import app.repo
    monkeypatch.setattr(app.repo, "DbRepository", boom)
    monkeypatch.setattr(mj, "env_value", lambda name: None if name == "VOYAGE_API_KEY" else "v")
    with pytest.raises(SystemExit) as e:
        mj.build(live=True, max_calls=1, live_embed=False)
    assert e.value.code == 2  # 설정 문제(미달 1과 구분)
    with pytest.raises(SystemExit) as e:
        mj.build(live=True, max_calls=1, live_embed=True)
    assert e.value.code == 2


def test_recording_repo_passes_place_vectors(mj):
    # 빠지면 벡터 읽기가 실패해 --live-embed여도 MMR이 꺼진 채(무작위) 잰다
    inner = mj.FixtureRepository(mj.FIXTURE_PATH)
    rec = mj.RecordingRepo(inner)
    model = mj.embed.FakeEmbedder.model
    assert rec.place_vectors("osaka", model) == inner.place_vectors("osaka", model)
