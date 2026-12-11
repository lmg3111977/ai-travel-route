"""정기 DB 백업(L3, D-063) 시험: pg_dump·pg_restore·업로드를 가짜로 바꿔 끼운다(DB·네트워크 없음)."""
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND / "backup"))

import backup  # noqa: E402

DB_URL = "postgresql://postgres.abc:s3cretPw!@aws-0-ap-northeast-1.pooler.supabase.com:5432/postgres"
BUCKET = "gs://ai-travel-backup-test"
NOW = datetime(2026, 12, 9, 23, 30, tzinfo=timezone.utc)  # 일본은 이미 12-10이지만 이름은 UTC 날짜

# 데이터까지 담는 표(개인정보·구글 유래 좌표 없음). 새 표가 생기면 여기나 backup.EXCLUDED_DATA 중 하나에 넣어야 시험이 통과한다.
DATA_TABLES = {"city", "place", "place_text", "station", "place_check",  # place_check: D-068 우리 판단 기록
               "jp_unit", "region", "region_unit"}  # D-087 전국 권역(개인정보·구글 유래 값 없음)


def toc(data_tables, extra_tables=()):
    """pg_restore --list 출력 모양(TABLE + TABLE DATA 줄)."""
    lines = [";", "; Archive created at 2026-12-09 23:30:00 UTC", ";"]
    n = 3000
    for t in sorted({*data_tables, *extra_tables}):
        n += 1
        lines.append(f"{n}; 1259 16400 TABLE public {t} postgres")
    for t in sorted(data_tables):
        n += 1
        lines.append(f"{n}; 0 16400 TABLE DATA public {t} postgres")
    return "\n".join(lines) + "\n"


GOOD_TOC = toc({"city", "place", "place_text", "station", "schema_migrations"}, backup.EXCLUDED_DATA)


def data_sql(place_rows=3):
    """pg_restore --data-only --file=- 출력 모양(COPY ... FROM stdin; 행들, 끝 줄은 역슬래시+점)."""
    rows = "".join(f"pl_{i:03d}\tosaka\n" for i in range(place_rows))
    return ("--\n-- PostgreSQL database dump\n--\n"
            "COPY public.city (id, name) FROM stdin;\nosaka\t大阪\n\\.\n\n"
            f"COPY public.place (id, city_id) FROM stdin;\n{rows}\\.\n")


class Fake:
    def __init__(self, listing=GOOD_TOC, dump_rc=0, dump_bytes=b"PGDMP-fake", upload_error=None, sql=None,
                 data_rc=0):
        self.listing, self.dump_rc, self.dump_bytes, self.upload_error = listing, dump_rc, dump_bytes, upload_error
        self.sql, self.data_rc = data_sql() if sql is None else sql, data_rc
        self.dump_args = None
        self.uploads = []

    def run(self, args, timeout):
        if args[0] == "pg_dump":
            self.dump_args = args
            out = next(a.split("=", 1)[1] for a in args if a.startswith("--file="))
            if self.dump_rc == 0:
                Path(out).write_bytes(self.dump_bytes)
            return backup.Result(self.dump_rc, "", f"pg_dump: error: connection to {DB_URL} failed" if self.dump_rc else "")
        assert args[0] == "pg_restore"
        if args[1] == "--list":
            return backup.Result(0, self.listing, "")
        assert args[1:3] == ["--data-only", "--file=-"]
        return backup.Result(self.data_rc, self.sql if self.data_rc == 0 else "", "pg_restore: error: could not read"
                             if self.data_rc else "")

    def upload(self, path, bucket, name):
        if self.upload_error:
            raise self.upload_error
        self.uploads.append((Path(path).read_bytes(), bucket, name))


def run_main(fake, capsys, env=None, argv=()):
    env = {"DATABASE_URL": DB_URL, "BACKUP_BUCKET": BUCKET} if env is None else env
    code = backup.main(list(argv), env=env, now=NOW, run=fake.run, upload=fake.upload)
    out = capsys.readouterr().out
    logs = [json.loads(line) for line in out.splitlines() if line.startswith("{")]
    return code, out, logs


def test_excluded_tables_are_the_five():
    assert backup.EXCLUDED_DATA == ("rec_log", "rate_limit", "place_geo_cache", "mymaps_row", "feedback")


def test_dump_args_exclude_all_five_and_match_manual_options():
    args = backup.dump_args("/tmp/x.dump", DB_URL)
    for t in backup.EXCLUDED_DATA:
        assert f"--exclude-table-data=public.{t}" in args
    for opt in ("-Fc", "--no-owner", "--no-privileges"):
        assert opt in args
    assert args[args.index("-n") + 1] == "public"
    assert "--file=/tmp/x.dump" in args


def test_every_migration_table_is_classified():
    """새 표가 생기면 데이터를 백업에 넣을지(개인정보·구글 좌표 여부) 정해야 한다."""
    sql = "\n".join(p.read_text(encoding="utf-8") for p in (BACKEND / "migrations").glob("*.sql"))
    tables = set(re.findall(r"CREATE TABLE(?: IF NOT EXISTS)?\s+(?:public\.)?(\w+)", sql, re.I))
    assert tables == DATA_TABLES | set(backup.EXCLUDED_DATA)


def test_object_name_uses_utc_date():
    assert backup.object_name(NOW) == "public_20261209.dump"


def test_success_uploads_once_and_logs_summary(capsys):
    fake = Fake()
    code, out, logs = run_main(fake, capsys)
    assert code == 0
    assert len(fake.uploads) == 1
    data, bucket, name = fake.uploads[0]
    assert (data, bucket, name) == (b"PGDMP-fake", "ai-travel-backup-test", "public_20261209.dump")
    last = logs[-1]
    assert last["severity"] == "INFO" and last["message"] == "backup_uploaded"
    assert last["object"] == "gs://ai-travel-backup-test/public_20261209.dump"
    assert last["bytes"] == len(b"PGDMP-fake")
    assert last["tables"] == 5 + 5  # TABLE 줄 수(구조 포함 10표)
    assert last["data_tables"] == 5
    assert last["place_rows"] == 3
    assert DB_URL not in out and "s3cretPw!" not in out


@pytest.mark.parametrize("listing,reason", [
    (toc({"city", "place", "rec_log"}), "excluded_table_has_data"),
    (toc({"city", "place", "feedback"}), "excluded_table_has_data"),
    (toc({"city", "station"}), "place_data_missing"),
    ("", "place_data_missing"),
])
def test_bad_listing_blocks_upload(capsys, listing, reason):
    fake = Fake(listing=listing)
    code, out, logs = run_main(fake, capsys)
    assert code == 1
    assert fake.uploads == []
    assert logs[-1]["severity"] == "ERROR" and logs[-1]["reason"] == reason
    assert DB_URL not in out


def test_pg_dump_failure_blocks_upload_and_hides_db_url(capsys):
    fake = Fake(dump_rc=1)
    code, out, logs = run_main(fake, capsys)
    assert code == 1 and fake.uploads == []
    assert logs[-1]["reason"] == "pg_dump_failed"
    assert DB_URL not in out and "s3cretPw!" not in out and "[REDACTED]" in out


def test_libpq_error_hides_host_user_and_decoded_password(capsys):
    """libpq 오류는 postgres:// 없이 호스트·사용자를 따옴표로 낸다."""
    url = "postgresql://postgres.abc:p%40ss%2Fword@aws-0-ap-northeast-1.pooler.supabase.com:5432/postgres"
    stderr = ('pg_dump: error: connection to server at "aws-0-ap-northeast-1.pooler.supabase.com" (1.2.3.4), port 5432 '
              'failed: FATAL: password authentication failed for user "postgres.abc" (tried p@ss/word)')

    class F(Fake):
        def run(self, args, timeout):
            return backup.Result(1, "", stderr)

    code, out, logs = run_main(F(), capsys, env={"DATABASE_URL": url, "BACKUP_BUCKET": BUCKET})
    assert code == 1 and logs[-1]["reason"] == "pg_dump_failed"
    for s in ("pooler.supabase.com", "postgres.abc", "p@ss/word", "p%40ss"):
        assert s not in out


def test_malformed_database_url_still_logs_json(capsys):
    code, out, logs = run_main(Fake(dump_rc=1), capsys,
                               env={"DATABASE_URL": "postgresql://u:pa[ss@host/db", "BACKUP_BUCKET": BUCKET})
    assert code == 1 and logs and logs[-1]["severity"] == "ERROR"
    assert "pa[ss" not in out


@pytest.mark.parametrize("fake,reason", [
    (lambda: Fake(sql=data_sql(place_rows=0)), "place_rows_empty"),
    (lambda: Fake(sql="COPY public.city (id) FROM stdin;\nosaka\n\\.\n"), "place_rows_empty"),
    (lambda: Fake(data_rc=1), "pg_restore_data_failed"),
])
def test_unreadable_or_empty_place_data_blocks_upload(capsys, fake, reason):
    f = fake()
    code, _, logs = run_main(f, capsys)
    assert code == 1 and f.uploads == []
    assert logs[-1]["reason"] == reason


def test_count_copy_rows():
    assert backup.count_copy_rows(data_sql(place_rows=7), "place") == 7
    assert backup.count_copy_rows(data_sql(place_rows=7), "city") == 1
    assert backup.count_copy_rows(data_sql(), "station") == 0


def test_empty_dump_blocks_upload(capsys):
    fake = Fake(dump_bytes=b"")
    code, _, logs = run_main(fake, capsys)
    assert code == 1 and fake.uploads == []
    assert logs[-1]["reason"] == "dump_empty"


def test_existing_object_has_its_own_reason(capsys):
    fake = Fake(upload_error=backup.BackupError("object_exists", "412"))
    code, _, logs = run_main(fake, capsys)
    assert code == 1 and logs[-1]["reason"] == "object_exists"


def test_upload_error_exits_1_without_secret(capsys):
    fake = Fake(upload_error=RuntimeError(f"403 Forbidden while using {DB_URL}"))
    code, out, logs = run_main(fake, capsys)
    assert code == 1
    assert logs[-1]["reason"] == "upload_failed"
    assert DB_URL not in out and "s3cretPw!" not in out


@pytest.mark.parametrize("env,reason", [
    ({"BACKUP_BUCKET": BUCKET}, "missing_database_url"),
    ({"DATABASE_URL": DB_URL}, "bad_bucket"),
    ({"DATABASE_URL": DB_URL, "BACKUP_BUCKET": "ai-travel-backup"}, "bad_bucket"),
    ({"DATABASE_URL": DB_URL, "BACKUP_BUCKET": "gs://bucket/sub"}, "bad_bucket"),
])
def test_config_errors(capsys, env, reason):
    fake = Fake()
    code, out, logs = run_main(fake, capsys, env=env)
    assert code == 1 and fake.dump_args is None and fake.uploads == []
    assert logs[-1]["reason"] == reason
    assert DB_URL not in out


def test_error_log_is_error_reporting_shape(capsys):
    code, _, logs = run_main(Fake(listing=""), capsys, env={"DATABASE_URL": DB_URL, "BACKUP_BUCKET": BUCKET,
                                                            "CLOUD_RUN_JOB": "db-backup"})
    err = logs[-1]
    assert err["@type"].endswith("ReportedErrorEvent")
    assert err["serviceContext"]["service"] == "db-backup"


def test_dry_run_prints_args_and_name_without_db_or_network(capsys):
    fake = Fake()
    code, out, _ = run_main(fake, capsys, env={}, argv=["--dry-run"])
    assert code == 0
    assert fake.dump_args is None and fake.uploads == []
    assert "pg_dump -Fc --no-owner --no-privileges -n public" in out
    for t in backup.EXCLUDED_DATA:
        assert f"--exclude-table-data=public.{t}" in out
    assert "gs://<BACKUP_BUCKET>/public_20261209.dump" in out


def test_dry_run_hides_db_url(capsys):
    code, out, _ = run_main(Fake(), capsys, argv=["--dry-run"])
    assert code == 0
    assert DB_URL not in out and "s3cretPw!" not in out
    assert "gs://ai-travel-backup-test/public_20261209.dump" in out
