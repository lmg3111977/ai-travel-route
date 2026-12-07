"""스키마 변경 적용(L3b): backend/migrations/NNNN_이름.sql을 번호 순서대로 한 번씩, 파일마다 한 트랜잭션으로
DATABASE_URL의 DB에 적용하고 적용 기록 표 schema_migrations에 남긴다. 여러 번 돌려도 안전하다(적용된 번호는 건너뜀).

  python -X utf8 scripts/apply_schema.py            # DB에 적용(DB 변경이라 민규 승인 후)
  python -X utf8 scripts/apply_schema.py --dry-run  # DB 없이 파일 목록과 이름·번호 검사만

규칙
- 스키마를 바꿀 때는 다음 번호 파일(예: 0002_rec_log_index.sql)을 추가한다. 적용된 파일은 고치지 않는다(체크섬이 다르면 멈춤).
- 새 표는 그 파일에서 RLS를 켠다(L1, 시험이 검사). 이름은 4자리 번호_소문자·숫자·밑줄.sql.
- 멈추는 경우: 같은 번호 두 개, 적용된 가장 큰 번호보다 작은 새 파일, 파일이 없는 적용 기록.
- 0001은 기준선(S2a~R5·L1 스키마): 기록 표가 비어 있고 기준선 표(BASELINE_TABLES)가 모두 있고 RLS도 켜져 있으면(운영 DB)
  실행 없이 기록만 한다 — 이미 있는 스키마에 RLS 켜기 같은 잠금 문장을 다시 돌리지 않으려고. 아니면 실행한다(멱등).
"""
import argparse
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

from ingest_common import BACKEND

MIGRATIONS = BACKEND / "migrations"
NAME_RE = re.compile(r"^(\d{4})_[a-z0-9]+(?:_[a-z0-9]+)*\.sql$")
BASELINE_TABLES = ("city", "place", "place_text", "mymaps_row", "place_geo_cache", "rec_log", "rate_limit", "station")

BOOTSTRAP_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version    integer PRIMARY KEY,
    name       text NOT NULL,
    checksum   text NOT NULL,          -- 파일 내용 sha256(적용 뒤 파일이 바뀌면 멈춤)
    applied_at timestamptz NOT NULL DEFAULT now(),
    ran        boolean NOT NULL        -- false = 기준선을 실행 없이 기록만 함
);
ALTER TABLE schema_migrations ENABLE ROW LEVEL SECURITY;
"""
APPLIED_SQL = "SELECT version, checksum FROM schema_migrations"
# 기준선 표 중 있고 RLS(L1)도 켜진 표 수 — RLS가 꺼진 표가 있으면 기준선을 실행해(멱등) 잠금까지 맞춘다
BASELINE_SQL = """
SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relname = ANY(%s) AND c.relrowsecurity
"""
LOCK_SQL = "LOCK TABLE schema_migrations IN EXCLUSIVE MODE"  # 동시에 두 번 돌려도 한 번만 적용
CHECK_SQL = "SELECT 1 FROM schema_migrations WHERE version = %s"
INSERT_SQL = "INSERT INTO schema_migrations (version, name, checksum, ran) VALUES (%s, %s, %s, %s)"


class MigrationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str
    checksum: str


def load_migrations(folder: Path) -> list[Migration]:
    migs, seen = [], {}
    for path in sorted(folder.glob("*.sql")):
        m = NAME_RE.match(path.name)
        if not m:
            raise MigrationError(f"파일 이름이 규칙(NNNN_소문자_이름.sql)에 맞지 않음: {path.name}")
        version = int(m.group(1))
        if version in seen:
            raise MigrationError(f"같은 번호 {version:04d}: {seen[version]}, {path.name}")
        seen[version] = path.name
        sql = path.read_text(encoding="utf-8")  # 줄바꿈을 LF로 읽음 → git autocrlf로 CRLF여도 체크섬 같음(시험)
        migs.append(Migration(version, path.stem, sql, hashlib.sha256(sql.encode("utf-8")).hexdigest()))
    return sorted(migs, key=lambda m: m.version)


def plan(migs: list[Migration], applied: dict[int, str], baseline_present: bool) -> list[tuple[Migration, str]]:
    """적용할 (파일, 'run'|'mark') 목록. applied = {번호: 체크섬}(schema_migrations)."""
    by_version = {m.version: m for m in migs}
    for v in sorted(applied):
        if v not in by_version:
            raise MigrationError(f"적용 기록 {v:04d}의 파일이 없음")
        if applied[v] != by_version[v].checksum:
            raise MigrationError(f"적용된 {by_version[v].name}의 내용이 바뀜 — 고치지 말고 새 번호 파일로")
    pending = [m for m in migs if m.version not in applied]
    if applied and pending and pending[0].version < max(applied):
        raise MigrationError(f"{pending[0].name}가 이미 적용된 {max(applied):04d}보다 앞 번호")
    return [(m, "mark" if m.version == 1 and not applied and baseline_present else "run") for m in pending]


def apply(conn, steps: list[tuple[Migration, str]]) -> list[str]:
    """파일마다 한 트랜잭션: 표 잠금 → 다시 확인 → (실행) → 기록. 실패하면 그 파일만 되돌리고 멈춘다."""
    done = []
    for m, action in steps:
        with conn.transaction():
            conn.execute(LOCK_SQL)
            if conn.execute(CHECK_SQL, (m.version,)).fetchone():
                continue
            if action == "run":
                conn.execute(m.sql)  # 파라미터가 없으면 여러 문장을 한 번에 보낼 수 있다
            conn.execute(INSERT_SQL, (m.version, m.name, m.checksum, action == "run"))
        done.append(f"{m.name} {'실행' if action == 'run' else '기록만'}")
    return done


def connect():
    from app.db import connect as db_connect
    return db_connect()


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--dry-run", action="store_true", help="DB 없이 파일 목록·검사만")
    args = p.parse_args(argv)
    migs = load_migrations(MIGRATIONS)
    if args.dry_run:
        for m in migs:
            print(f"[schema] {m.name} sha256={m.checksum[:12]}")
        print(f"[schema] 파일 {len(migs)}개. 실제로 적용할 것은 DB의 schema_migrations로 정해짐"
              f"(빈 기록 + 기준선 표 {len(BASELINE_TABLES)}개 있음 → 0001은 기록만)")
        return
    with connect() as conn:
        with conn.transaction():
            conn.execute(BOOTSTRAP_SQL)
            applied = dict(conn.execute(APPLIED_SQL).fetchall())
            present = conn.execute(BASELINE_SQL, (list(BASELINE_TABLES),)).fetchone()[0] == len(BASELINE_TABLES)
        steps = plan(migs, applied, present)
        done = apply(conn, steps)
        for line in done:
            print(f"[schema] {line}")
        print(f"[schema] 이번에 {len(done)}건(실행·기록만), 적용 기록 {len(applied) + len(done)}건 — 최신 {migs[-1].name}")


if __name__ == "__main__":
    main()
