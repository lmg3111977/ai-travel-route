"""정기 DB 백업(L3, D-063): 운영 DB의 public 스키마를 pg_dump로 떠서 Cloud Storage에 올린다. Cloud Run Job으로 돈다.

  python backup.py            # DATABASE_URL·BACKUP_BUCKET(gs://버킷) 필요. 성공 0, 실패 1
  python backup.py --dry-run  # DB·네트워크 없이 pg_dump 인자와 올릴 이름만 출력

- 옵션은 손으로 뜨던 것과 같다(INDEX "백업 다시 뜸"): -Fc --no-owner --no-privileges -n public.
  EXCLUDED_DATA 표는 구조만(개인정보·구글 유래 좌표, D-051·방침 2절 "백업에 넣지 않음").
- 올리기 전에 pg_restore --list로 열어 보고, 데이터가 든 표에 제외 표가 없고 place가 있어야 올린다. 이어서
  pg_restore --data-only로 데이터 블록을 끝까지 읽어(DB 없이) 깨진 덤프를 걸러 내고, place 행이 1개 이상이어야 올린다.
- 파일 이름은 public_YYYYMMDD.dump(UTC 날짜). 이미 있으면 덮어쓰지 않고 실패한다(if_generation_match=0, 실행 계정도
  objectCreator라 덮어쓰기·삭제 권한 없음). 30일 보관은 버킷 수명 주기 규칙이 지운다(코드는 지우지 않음).
- 로그는 표준 출력에 JSON 한 줄(Cloud Logging 형식, ERROR는 Error Reporting 형식). 이미지에 app 패키지가 없어
  backend/app/logs.py와 같은 형식·가림 규칙(DB 주소·비밀번호·postgres 주소 모양 → [REDACTED])을 여기 따로 둔다.
  libpq 오류는 주소 없이 호스트·사용자만 내므로 그 둘(과 디코딩한 비밀번호)도 가린다.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

EXCLUDED_DATA = ("rec_log", "rate_limit", "place_geo_cache", "mymaps_row", "feedback")
REQUIRED_DATA = "place"
DUMP_TIMEOUT_S = 600
LIST_TIMEOUT_S = 60
DATA_READ_TIMEOUT_S = 300
UPLOAD_TIMEOUT_S = 120

ERROR_EVENT_TYPE = "type.googleapis.com/google.devtools.clouderrorreporting.v1beta1.ReportedErrorEvent"
REDACTED = "[REDACTED]"
_PG_URL = re.compile(r"postgres(?:ql)?://\S+")
_TOC_ENTRY = re.compile(r"^\d+;\s+\d+\s+\d+\s+(TABLE DATA|TABLE)\s+(\S+)\s+(\S+)")
_BUCKET = re.compile(r"^gs://([a-z0-9][a-z0-9._-]{1,220}[a-z0-9])/?$")


@dataclass
class Result:
    returncode: int
    stdout: str
    stderr: str


class BackupError(Exception):
    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(reason)
        self.reason, self.detail = reason, detail


class Logger:
    def __init__(self, env) -> None:
        url = (env.get("DATABASE_URL") or "").strip()
        secrets = [url] if url else []
        try:
            u = urlparse(url)
            parts = [u.password, u.hostname, u.username]
        except ValueError:  # 인코딩 안 된 [ ] 등: 주소 전체와 postgres:// 모양 가림만 남는다
            parts = []
        for part in parts:
            if part:
                secrets += [part, unquote(part)]
        self.secrets = sorted(set(secrets), key=len, reverse=True)
        self.service = env.get("CLOUD_RUN_JOB") or "db-backup"

    def scrub(self, text: str) -> str:
        text = _PG_URL.sub(REDACTED, text)
        for s in self.secrets:
            if len(s) >= 3:
                text = text.replace(s, REDACTED)
        return text

    def log(self, severity: str, message: str, **fields) -> None:
        # 값마다 가린 뒤 직렬화(직렬화한 줄을 가리면 postgres 주소 모양 정규식이 따옴표까지 먹어 JSON이 깨진다)
        fields = {k: self.scrub(v) if isinstance(v, str) else v for k, v in fields.items()}
        entry = {"severity": severity, "message": self.scrub(message), "logger": "backup", **fields}
        if severity == "ERROR":
            entry["@type"] = ERROR_EVENT_TYPE
            entry["serviceContext"] = {"service": self.service}
        print(json.dumps(entry, ensure_ascii=False), flush=True)


def dump_args(out_path: str, database_url: str) -> list[str]:
    return ["pg_dump", "-Fc", "--no-owner", "--no-privileges", "-n", "public",
            *(f"--exclude-table-data=public.{t}" for t in EXCLUDED_DATA),
            f"--file={out_path}", f"--dbname={database_url}"]


def object_name(now: datetime) -> str:
    return f"public_{now.astimezone(timezone.utc):%Y%m%d}.dump"


def parse_bucket(value: str | None) -> str:
    m = _BUCKET.match((value or "").strip())
    if not m:
        raise BackupError("bad_bucket", "BACKUP_BUCKET은 gs://버킷이름 꼴이어야 함")
    return m.group(1)


def inspect_listing(listing: str) -> tuple[int, list[str]]:
    """pg_restore --list 출력 → (표 수, 데이터가 든 public 표 목록). 조건이 어긋나면 BackupError."""
    tables, data = 0, []
    for line in listing.splitlines():
        m = _TOC_ENTRY.match(line)
        if not m or m.group(2) != "public":
            continue
        if m.group(1) == "TABLE":
            tables += 1
        else:
            data.append(m.group(3))
    leaked = sorted(set(data) & set(EXCLUDED_DATA))
    if leaked:
        raise BackupError("excluded_table_has_data", ",".join(leaked))
    if REQUIRED_DATA not in data:
        raise BackupError("place_data_missing")
    return tables, sorted(data)


def count_copy_rows(sql: str, table: str) -> int:
    """pg_restore --data-only 출력에서 public.<table> COPY 블록의 행 수."""
    head = f"COPY public.{table} "
    rows, inside = 0, False
    for line in sql.splitlines():
        if inside:
            if line == "\\.":
                return rows
            rows += 1
        elif line.startswith(head) and line.endswith("FROM stdin;"):
            inside = True
    return rows


def default_run(args: list[str], timeout: int) -> Result:
    p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    return Result(p.returncode, p.stdout, p.stderr)


def default_upload(path: str, bucket: str, name: str) -> None:
    from google.api_core.exceptions import PreconditionFailed  # 이미지에만 설치(백엔드 테스트 환경에는 없음)
    from google.cloud import storage

    blob = storage.Client().bucket(bucket).blob(name)
    try:
        blob.upload_from_filename(path, content_type="application/octet-stream", timeout=UPLOAD_TIMEOUT_S,
                                  if_generation_match=0)  # 같은 이름이 있으면 412(덮어쓰지 않음)
    except PreconditionFailed as e:
        # 같은 날 이미 올렸거나, 업로드 응답을 잃은 뒤 재시도가 412를 받은 경우(파일은 있을 수 있음)
        raise BackupError("object_exists", f"gs://{bucket}/{name} 이미 있음 — gcloud storage ls로 확인") from e


def run_backup(env, now: datetime, run, upload, log: Logger) -> None:
    database_url = (env.get("DATABASE_URL") or "").strip()
    if not database_url:
        raise BackupError("missing_database_url")
    bucket = parse_bucket(env.get("BACKUP_BUCKET"))
    name = object_name(now)
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / name)
        r = run(dump_args(path, database_url), DUMP_TIMEOUT_S)
        if r.returncode != 0:
            raise BackupError("pg_dump_failed", r.stderr.strip()[-2000:])
        size = Path(path).stat().st_size if Path(path).exists() else 0
        if size == 0:
            raise BackupError("dump_empty")
        lr = run(["pg_restore", "--list", path], LIST_TIMEOUT_S)
        if lr.returncode != 0:
            raise BackupError("pg_restore_list_failed", lr.stderr.strip()[-2000:])
        tables, data = inspect_listing(lr.stdout)
        dr = run(["pg_restore", "--data-only", "--file=-", path], DATA_READ_TIMEOUT_S)
        if dr.returncode != 0:
            raise BackupError("pg_restore_data_failed", dr.stderr.strip()[-2000:])
        place_rows = count_copy_rows(dr.stdout, REQUIRED_DATA)
        if place_rows == 0:
            raise BackupError("place_rows_empty")
        try:
            upload(path, bucket, name)
        except BackupError:
            raise
        except Exception as e:  # noqa: BLE001 — 어떤 실패든 종료 1과 로그 한 줄로
            raise BackupError("upload_failed", f"{type(e).__name__}: {e}"[-2000:]) from e
    log.log("INFO", "backup_uploaded", object=f"gs://{bucket}/{name}", bytes=size, tables=tables,
            data_tables=len(data), data_table_names=data, place_rows=place_rows)


def dry_run(env, now: datetime) -> None:
    bucket = (env.get("BACKUP_BUCKET") or "").strip().rstrip("/") or "gs://<BACKUP_BUCKET>"
    args = dump_args(f"/tmp/{object_name(now)}", "<DATABASE_URL>")
    print(" ".join(args))
    print(f"upload: {bucket}/{object_name(now)}")


def main(argv=None, env=None, now=None, run=default_run, upload=default_upload) -> int:
    argv = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    now = now or datetime.now(timezone.utc)
    log = Logger(env)
    if "--dry-run" in argv:
        dry_run(env, now)
        return 0
    try:
        run_backup(env, now, run, upload, log)
    except BackupError as e:
        log.log("ERROR", "backup_failed", reason=e.reason, detail=e.detail)
        return 1
    except Exception as e:  # noqa: BLE001 — 예상 못 한 실패도 같은 형식으로(타임아웃 등)
        log.log("ERROR", "backup_failed", reason="unexpected", detail=f"{type(e).__name__}: {e}"[-2000:])
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
