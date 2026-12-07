"""L3b 스키마 변경 파일(backend/migrations) 시험: 순서·한 번만·재실행 안전·기준선 처리. DB 없음(가짜 연결)."""
import re
from contextlib import contextmanager

import pytest

from tests.test_ingest import BACKEND, load

ap = load("apply_schema")


def write(folder, name, sql="SELECT 1;"):
    (folder / name).write_text(sql, encoding="utf-8")


@pytest.fixture
def mig(tmp_path):
    write(tmp_path, "0001_baseline.sql", "CREATE TABLE IF NOT EXISTS a (id int);")
    write(tmp_path, "0002_add_b.sql", "ALTER TABLE a ADD COLUMN b int;")
    write(tmp_path, "0010_add_c.sql", "ALTER TABLE a ADD COLUMN c int;")
    return tmp_path


def applied_of(migs, *versions):
    return {m.version: m.checksum for m in migs if m.version in versions}


# ---------- 파일 읽기 ----------

def test_files_load_in_number_order(mig):
    migs = ap.load_migrations(mig)
    assert [(m.version, m.name) for m in migs] == [(1, "0001_baseline"), (2, "0002_add_b"), (10, "0010_add_c")]


@pytest.mark.parametrize("bad", ["2_x.sql", "0003-x.sql", "0003_X.sql", "0003_.sql"])
def test_badly_named_sql_file_is_refused(mig, bad):
    write(mig, bad)
    with pytest.raises(ap.MigrationError, match="이름"):
        ap.load_migrations(mig)


def test_checksum_ignores_crlf(tmp_path):
    """git autocrlf로 다른 PC에서 CRLF로 받아도 적용된 파일이 '바뀜'으로 보이지 않게."""
    (tmp_path / "0001_a.sql").write_bytes(b"SELECT 1;\nSELECT 2;\n")
    lf = ap.load_migrations(tmp_path)[0].checksum
    (tmp_path / "0001_a.sql").write_bytes(b"SELECT 1;\r\nSELECT 2;\r\n")
    assert ap.load_migrations(tmp_path)[0].checksum == lf


def test_duplicate_number_is_refused(mig):
    write(mig, "0002_other.sql")
    with pytest.raises(ap.MigrationError, match="0002"):
        ap.load_migrations(mig)


def test_real_folder_has_baseline_with_all_baseline_tables():
    migs = ap.load_migrations(ap.MIGRATIONS)
    assert migs[0].version == 1 and migs[0].name == "0001_baseline"
    tables = re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", migs[0].sql)
    assert sorted(tables) == sorted(ap.BASELINE_TABLES)  # 기준선 판정이 보는 표 = 기준선이 만드는 표


# ---------- 계획(어떤 파일을 실행·기록만·건너뛸지) ----------

def test_empty_db_runs_everything_in_order(mig):
    migs = ap.load_migrations(mig)
    steps = ap.plan(migs, applied={}, baseline_present=False)
    assert [(m.version, action) for m, action in steps] == [(1, "run"), (2, "run"), (10, "run")]


def test_existing_production_schema_marks_baseline_only(mig):
    """운영 DB: 기록 표는 비었지만 기준선 표가 다 있음 → 0001은 실행 없이 기록만, 그 뒤 번호는 실행."""
    migs = ap.load_migrations(mig)
    steps = ap.plan(migs, applied={}, baseline_present=True)
    assert [(m.version, action) for m, action in steps] == [(1, "mark"), (2, "run"), (10, "run")]


def test_rerun_after_everything_applied_does_nothing(mig):
    migs = ap.load_migrations(mig)
    assert ap.plan(migs, applied_of(migs, 1, 2, 10), baseline_present=True) == []


def test_only_new_files_run(mig):
    migs = ap.load_migrations(mig)
    steps = ap.plan(migs, applied_of(migs, 1, 2), baseline_present=True)
    assert [(m.version, action) for m, action in steps] == [(10, "run")]


def test_baseline_is_not_marked_once_records_exist(mig):
    """기록이 있으면 '기록만'은 0001에만, 기록이 빈 DB에서만 쓴다."""
    migs = ap.load_migrations(mig)
    steps = ap.plan(migs, applied_of(migs, 1), baseline_present=True)
    assert all(action == "run" for _, action in steps)


def test_edited_applied_file_is_refused(mig):
    migs = ap.load_migrations(mig)
    applied = applied_of(migs, 1, 2)
    applied[2] = "0" * 64
    with pytest.raises(ap.MigrationError, match="0002"):
        ap.plan(migs, applied, baseline_present=True)


def test_new_file_older_than_applied_is_refused(mig):
    migs = ap.load_migrations(mig)
    applied = applied_of(migs, 1, 10)  # 0002가 나중에 끼어든 경우
    with pytest.raises(ap.MigrationError, match="0002"):
        ap.plan(migs, applied, baseline_present=True)


def test_record_without_file_is_refused(mig):
    migs = ap.load_migrations(mig)
    applied = applied_of(migs, 1, 2) | {3: "x" * 64}
    with pytest.raises(ap.MigrationError, match="0003"):
        ap.plan(migs, applied, baseline_present=True)


# ---------- 적용(가짜 연결) ----------

class FakeConn:
    """execute를 기록하고, 트랜잭션마다 묶음으로 남긴다. fail_on 문장이 나오면 그 트랜잭션을 되돌린다."""

    def __init__(self, applied=(), fail_on=None):
        self.applied = set(applied)
        self.fail_on = fail_on
        self.txs, self._cur = [], None

    @contextmanager
    def transaction(self):
        self._cur = []
        pending = set()
        self._pending = pending
        try:
            yield
        except Exception:
            self.txs.append(("rollback", self._cur))
            raise
        self.applied |= pending
        self.txs.append(("commit", self._cur))

    def execute(self, sql, params=None):
        assert self._cur is not None, "트랜잭션 밖 실행"
        self._cur.append(sql)
        if self.fail_on and self.fail_on in sql:
            raise RuntimeError("SQL 오류")
        if sql == ap.INSERT_SQL:
            self._pending.add(params[0])
        row = (1,) if sql == ap.CHECK_SQL and params[0] in self.applied else None
        return type("R", (), {"fetchone": lambda _self: row})()


def test_each_file_runs_in_its_own_transaction_with_its_record(mig):
    migs = ap.load_migrations(mig)
    conn = FakeConn()
    done = ap.apply(conn, ap.plan(migs, {}, baseline_present=True))
    assert done == ["0001_baseline 기록만", "0002_add_b 실행", "0010_add_c 실행"]
    assert [status for status, _ in conn.txs] == ["commit"] * 3
    baseline, second, _ = (stmts for _, stmts in conn.txs)
    assert migs[0].sql not in baseline and ap.INSERT_SQL in baseline   # 기준선은 기록만
    assert second.index(migs[1].sql) < second.index(ap.INSERT_SQL)     # 파일 SQL 다음에 같은 트랜잭션에서 기록
    assert conn.applied == {1, 2, 10}


def test_failed_file_rolls_back_and_stops(mig):
    migs = ap.load_migrations(mig)
    conn = FakeConn(applied={1}, fail_on="ADD COLUMN b")
    with pytest.raises(RuntimeError):
        ap.apply(conn, ap.plan(migs, applied_of(migs, 1), baseline_present=True))
    assert [status for status, _ in conn.txs] == ["rollback"]  # 0002 실패 → 기록 없음, 0010은 시도 안 함
    assert conn.applied == {1}


def test_file_recorded_meanwhile_is_skipped(mig):
    """동시에 다른 실행이 먼저 적용했으면(표 잠금 뒤 다시 확인) 건너뛴다 — 한 번만 적용."""
    migs = ap.load_migrations(mig)
    conn = FakeConn(applied={2})
    done = ap.apply(conn, [(migs[1], "run")])
    assert done == []
    assert migs[1].sql not in conn.txs[0][1]


# ---------- 명령 ----------

def test_dry_run_lists_files_without_db(monkeypatch, mig, capsys):
    monkeypatch.setattr(ap, "MIGRATIONS", mig)
    monkeypatch.setattr(ap, "connect", lambda: pytest.fail("dry-run이 DB에 연결함"))
    ap.main(["--dry-run"])
    out = capsys.readouterr().out
    assert "0001_baseline" in out and "0002_add_b" in out and "0010_add_c" in out


def test_schema_sql_is_gone():
    """옛 방식(app/schema.sql 통째 실행)은 남기지 않는다 — 정본은 migrations/."""
    assert not (BACKEND / "app" / "schema.sql").exists()
