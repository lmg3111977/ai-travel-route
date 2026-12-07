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
