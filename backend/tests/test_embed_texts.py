"""R1 적재 스크립트(scripts/embed_texts.py)와 0002 변경 파일 시험. DB·네트워크 없음."""
import asyncio
import re

import pytest

from app import embed
from tests.test_ingest import load

et = load("embed_texts")
ap = load("apply_schema")


def row(pid, body="Castle park.", embed_hash=None, **kw):
    return {"id": pid, "name_ko": kw.get("name_ko", "오사카성"), "name_local": "大阪城", "theme": "sight",
            "area": "주오구", "body": body, "embed_hash": embed_hash}


def test_only_changed_places_are_targets():
    fe = embed.FakeEmbedder()
    same = row("pl_a")
    same_hash = et.make_targets([same], fe.model, fe.dim)[0].hash
    rows = [row("pl_a", embed_hash=same_hash), row("pl_b"), row("pl_c", embed_hash="old")]
    assert [t.id for t in et.make_targets(rows, fe.model, fe.dim)] == ["pl_b", "pl_c"]


def test_model_change_reembeds_everything():
    fe = embed.FakeEmbedder()
    h = et.make_targets([row("pl_a")], fe.model, fe.dim)[0].hash
    assert [t.id for t in et.make_targets([row("pl_a", embed_hash=h)], "voyage-4", 1024)] == ["pl_a"]


def test_token_estimate_counts_cjk_per_char_and_ascii_by_four():
    assert et.estimate_tokens("abcd" * 10) == 10
    assert et.estimate_tokens("오사카성") == 4


def test_run_embeds_in_batches_and_writes_vector_literal():
    class Recorder(embed.FakeEmbedder):
        batches = []

        async def embed(self, texts, input_type):
            assert input_type == "document"
            Recorder.batches.append(len(texts))
            return self.embed_sync(texts), 5

    written = []
    targets = et.make_targets([row(f"pl_{i}") for i in range(5)], embed.FAKE_MODEL, embed.FAKE_DIM)
    done, tokens = asyncio.run(et.run(targets, Recorder(), written.extend, batch_size=2))
    assert Recorder.batches == [2, 2, 1] and done == 5 and tokens == 15
    pid, literal, model, h = written[0]
    assert pid == "pl_0" and model == embed.FAKE_MODEL and h == targets[0].hash
    assert re.fullmatch(r"\[-?[0-9.e-]+(,-?[0-9.e-]+)*\]", literal)  # pgvector 글자 표현


def test_fixture_fake_run_needs_no_db_or_network(capsys):
    assert et.main(["--fixture", "--fake"]) == 0
    out = capsys.readouterr().out
    assert "대상 48곳" in out and "임베딩 48곳" in out


def test_dry_run_with_fixture_makes_no_calls(capsys):
    assert et.main(["--fixture", "--dry-run"]) == 0
    assert "호출 안 함" in capsys.readouterr().out


def test_fake_vectors_never_go_to_the_db():
    with pytest.raises(SystemExit):
        et.main(["--fake"])


def test_migration_0002_adds_vector_columns_matching_voyage_dim():
    migs = {m.version: m for m in ap.load_migrations(ap.MIGRATIONS)}
    sql = migs[2].sql
    assert "CREATE EXTENSION IF NOT EXISTS vector" in sql
    assert f"vector({embed.VOYAGE_DIM})" in sql
    for col in ("embedding", "embedding_model", "embed_hash"):
        assert re.search(rf"ADD COLUMN IF NOT EXISTS {col}\s", sql)


# ---------- 후보 단계 측정(scripts/measure_candidates.py, 가짜 모드) ----------

def test_measure_candidates_fake_has_no_quota_violations(capsys):
    mc = load("measure_candidates")
    assert mc.main(["--seeds", "3"]) == 0
    out = capsys.readouterr().out
    assert "몫 위반 합계 0건" in out and "note_night_view" in out


def test_measure_candidates_db_needs_live_embed():
    mc = load("measure_candidates")
    with pytest.raises(SystemExit):
        mc.main(["--db"])


def test_city_is_passed_to_select_and_fixture(capsys):
    class Conn:
        def __init__(self):
            self.calls = []

        def transaction(self):
            import contextlib
            return contextlib.nullcontext()

        def execute(self, sql, params):
            self.calls.append(params)

            class Cur:
                description = []

                def fetchall(self):
                    return []
            return Cur()

    conn = Conn()
    et.db_rows(conn, "tokyo")
    et.db_rows(conn)
    assert conn.calls == [("tokyo",), ("osaka",)]
    assert len(et.fixture_rows()) > 0 and et.fixture_rows("tokyo") == []  # fixture는 오사카만
    with pytest.raises(SystemExit):  # fixture에 도쿄 0곳 — '바뀐 장소 없음'으로 보이지 않게 멈춤
        et.main(["--fixture", "--fake", "--city", "tokyo"])
    assert et.main(["--fixture", "--fake"]) == 0 and "도시 osaka" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        et.main(["--fixture", "--city", "nagoya"])
