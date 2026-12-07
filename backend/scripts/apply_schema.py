"""app/schema.sql을 DATABASE_URL의 DB에 적용한다(psql 없이). 여러 번 실행해도 안전하다(IF NOT EXISTS).

  python scripts/apply_schema.py
"""
from ingest_common import BACKEND, run_db

SCHEMA = BACKEND / "app" / "schema.sql"


def main():
    sql = SCHEMA.read_text(encoding="utf-8")

    def work(conn):
        conn.execute(sql)  # 파라미터가 없으면 여러 문장을 한 번에 보낼 수 있다
        tables = conn.execute(
            "SELECT string_agg(table_name, ', ' ORDER BY table_name) FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_name = ANY(%s)",
            [["city", "place", "place_text", "mymaps_row", "place_geo_cache", "rec_log", "rate_limit", "station"]],
        ).fetchone()[0]
        print(f"[schema] 테이블: {tables}")

    run_db(work)


if __name__ == "__main__":
    main()
