import importlib.util
import socket
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "measure_first_pick.py"


@pytest.fixture
def measure():
    spec = importlib.util.spec_from_file_location("measure_first_pick", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def no_network(monkeypatch):
    def refuse(*a, **k):
        raise AssertionError("가짜 모드에서 네트워크를 쓰면 안 된다")
    # socket.socket 자체는 막지 않는다(윈도 asyncio 이벤트 루프가 내부 socketpair를 쓴다)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    from app import llm
    monkeypatch.setattr(llm, "AnthropicLLM", refuse)


def test_fake_mode_prints_table_per_model_without_network(measure, no_network, capsys):
    assert measure.main(["--fake", "--runs", "3", "--chunk-delay", "0"]) == 0
    out = capsys.readouterr().out
    for model_id in ("claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"):
        assert model_id in out
    for header in ("첫 장소 p50", "첫 장소 최대", "전체 p50", "유효율", "1회 비용", "첫 호출"):
        assert header in out
    assert "3/3" not in out  # 첫 호출은 p50·유효율 계산에서 빠져 2회만 센다
    assert "2/2" in out


def test_fake_candidates_are_twenty_with_fixed_aliases(measure):
    from app import llm
    assert [c.alias for c in measure.FAKE_CANDIDATES] == llm.ALIASES


def test_summary_separates_first_call(measure):
    runs = [
        measure.RunResult(run=1, first_pick_s=9.0, total_s=12.0, valid=True, errors=[],
                          usage={"input_tokens": 1000, "output_tokens": 100}, cost_usd=0.01,
                          stop_reason="end_turn"),
        measure.RunResult(run=2, first_pick_s=2.0, total_s=4.0, valid=True, errors=[],
                          usage={"input_tokens": 1000, "output_tokens": 100}, cost_usd=0.01,
                          stop_reason="end_turn"),
        measure.RunResult(run=3, first_pick_s=None, total_s=5.0, valid=False, errors=["x"],
                          usage={"input_tokens": 1000, "output_tokens": 100}, cost_usd=0.01,
                          stop_reason="end_turn"),
    ]
    s = measure.summarize(runs)
    assert s["first_call_first_pick_s"] == 9.0
    assert s["first_pick_p50_s"] == 2.0 and s["first_pick_max_s"] == 2.0  # 첫 pick이 없던 회는 제외
    assert s["valid"] == "1/2"
    assert s["cost_per_run_usd"] == pytest.approx(0.01)


def test_live_requires_key_and_never_prints_it(measure, monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(measure, "ENV_FILE", tmp_path / "missing.env")
    assert measure.main(["--live", "--runs", "1"]) == 2
    assert "ANTHROPIC_API_KEY" in capsys.readouterr().out


def test_read_key_from_env_file_only_that_variable(measure, tmp_path):
    env = tmp_path / ".env"
    env.write_text('OTHER=1\nANTHROPIC_API_KEY="dummy-value"\n', encoding="utf-8")
    assert measure.read_key_from_env_file(env) == "dummy-value"
    assert measure.read_key_from_env_file(tmp_path / "none.env") is None


def test_live_saves_fixture_in_fake_llm_format(measure, tmp_path):
    import json
    from app import llm
    rec = measure.fixture_record("claude-haiku-5-5", ["{", "}"], {"input_tokens": 1, "output_tokens": 2},
                                 "end_turn")
    path = tmp_path / "x.json"
    path.write_text(json.dumps(rec), encoding="utf-8")
    fake = llm.FakeLLM([path])
    assert fake  # FakeLLM이 그대로 읽을 수 있는 형식
    assert rec["chunks"] == ["{", "}"] and rec["usage"]["output_tokens"] == 2
