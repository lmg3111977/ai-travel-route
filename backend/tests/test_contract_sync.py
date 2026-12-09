"""core(TypeScript)에 손으로 복사한 계약 상수·ErrorCode가 backend/app/contract.py(정본)와 같은지 검사한다.

core/src/*.ts를 글자로 읽어 정규식으로 값을 뽑는다. 백엔드만 받은 경우(core 폴더 없음)는 건너뛴다.
"""
import re
from pathlib import Path
from typing import get_args

import pytest

from app import contract

CORE_SRC = Path(__file__).resolve().parents[2] / "core" / "src"


def _read(name: str) -> str:
    p = CORE_SRC / name
    if not p.exists():
        pytest.skip(f"core/src/{name} 없음(백엔드만 체크아웃)")
    return p.read_text(encoding="utf-8")


def _one(pattern: str, text: str) -> re.Match:
    m = re.search(pattern, text)
    assert m, f"core 소스에서 {pattern!r}를 찾지 못함(이름이 바뀌었으면 이 시험도 고친다)"
    return m


def test_seen_max_matches_exclude_max():
    m = _one(r"export const SEEN_MAX = (\d+);", _read("replace.ts"))
    assert int(m.group(1)) == contract.EXCLUDE_MAX


def test_place_id_pattern_matches():
    m = _one(r"const PLACE_ID = /(.+)/;", _read("replace.ts"))
    server = next(a.pattern for a in get_args(contract.PlaceId)[1:] if getattr(a, "pattern", None))
    assert m.group(1) == server


def test_note_max_matches():
    m = _one(r"export const NOTE_MAX = (\d+);", _read("conditions.ts"))
    assert int(m.group(1)) == contract.NOTE_MAX


def test_start_time_latest_matches():
    m = _one(r"const START_TIME_LATEST = \{([^}]*)\}", _read("conditions.ts"))
    core = dict(re.findall(r'(\w+):\s*"([0-9:]+)"', m.group(1)))
    assert core == contract.START_TIME_LATEST


def test_error_codes_match():
    m = _one(r"export type ErrorCode =([^;]*);", _read("contract.ts"))
    core = set(re.findall(r'"([A-Z_]+)"', m.group(1)))
    assert core == {e.value for e in contract.ErrorCode}
