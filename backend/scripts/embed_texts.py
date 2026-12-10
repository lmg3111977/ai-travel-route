"""R1 장소 임베딩 적재: 입력 문장(이름·테마·동네 + 위키보이지 글)의 해시가 바뀐 장소만 배치로 임베딩해 place.embedding에 쓴다.

  python -X utf8 scripts/embed_texts.py --fixture --fake  # DB·네트워크 없음: fixture 36곳 + 가짜 임베딩(흐름 확인)
  python -X utf8 scripts/embed_texts.py --dry-run         # DB 읽기만(SELECT): 대상 수·토큰 추정, Voyage·쓰기 없음
  python -X utf8 scripts/embed_texts.py                   # 실제(민규 승인 후): DB 읽기 → Voyage(document) → DB 쓰기
  python -X utf8 scripts/embed_texts.py --city tokyo --dry-run   # 도쿄 장소만(기본 --city osaka)

- 해시 = sha256(모델|차원|입력 문장). 모델·차원을 바꾸면 전부 다시 만든다. 배치마다 한 트랜잭션으로 쓴다.
- 서버는 embedding_model = 지금 모델인 벡터만 읽고, 10분 캐시라 적재 뒤 늦어도 10분이면 반영된다.
- 0002 적용 전에도 --dry-run은 돈다(모두 대상으로 셈). 키·DB 주소는 환경변수 또는 backend/.env에서 읽고 출력하지 않는다.
"""
import argparse
import asyncio
import json
import sys
from dataclasses import dataclass

from ingest_common import CITY, add_city_arg, env_value

from app import embed

BATCH = 128  # Voyage 한 요청 최대 1,000개·320K 토큰(voyage-4) — 124곳이면 1회

SELECT_SQL = """
SELECT p.id, COALESCE(p.name_ko, p.name_ja, p.name_en) AS name_ko,
       COALESCE(p.name_ja, p.name_en, p.name_ko) AS name_local, p.theme, p.area, t.body, {hash_col} AS embed_hash
FROM place p
LEFT JOIN LATERAL (
    SELECT body FROM place_text WHERE place_id = p.id AND source = 'wikivoyage' ORDER BY lang = 'en' DESC LIMIT 1
) t ON true
WHERE p.city = %s AND p.active AND p.theme IS NOT NULL
ORDER BY p.id
"""  # 글 선택은 서버(repo.PLACES_SQL)와 같게: 위키보이지, 영어판 먼저
UPDATE_SQL = "UPDATE place SET embedding = %s::vector, embedding_model = %s, embed_hash = %s WHERE id = %s"


@dataclass(frozen=True)
class Target:
    id: str
    text: str
    hash: str


def make_targets(rows: list[dict], model: str, dim: int) -> list[Target]:
    out = []
    for r in rows:
        text = embed.place_text(r["name_ko"], r["name_local"], r["theme"], r["area"], r["body"])
        h = embed.text_hash(text, model, dim)
        if r["embed_hash"] != h:
            out.append(Target(r["id"], text, h))
    return out


def estimate_tokens(text: str) -> int:
    """대략: 한·일 글자는 1자 ≈ 1토큰, 나머지는 4자 ≈ 1토큰(추정, 실제는 Voyage usage.total_tokens)."""
    wide = sum(1 for ch in text if ord(ch) > 0x2E7F)
    return wide + (len(text) - wide + 3) // 4


async def run(targets: list[Target], embedder, write, batch_size: int = BATCH) -> tuple[int, int]:
    """배치마다 임베딩 → write([(id, '[…]', 모델, 해시), …]). (쓴 수, 토큰)."""
    done = tokens = 0
    for i in range(0, len(targets), batch_size):
        chunk = targets[i:i + batch_size]
        vecs, used = await embedder.embed([t.text for t in chunk], "document")
        write([(t.id, json.dumps(v, separators=(",", ":")), embedder.model, t.hash) for t, v in zip(chunk, vecs)])
        done, tokens = done + len(chunk), tokens + used
    return done, tokens


def fixture_rows(city: str = CITY) -> list[dict]:
    from app.repo import FIXTURE_PATH, FixtureRepository
    return [{"id": r.id, "name_ko": r.name_ko, "name_local": r.name_local, "theme": r.theme, "area": r.area,
             "body": r.excerpt, "embed_hash": None} for r in FixtureRepository(FIXTURE_PATH).places(city)]


def db_rows(conn, city: str = CITY) -> list[dict]:
    import psycopg
    try:
        with conn.transaction():
            cur = conn.execute(SELECT_SQL.format(hash_col="p.embed_hash"), (city,))
    except psycopg.errors.UndefinedColumn:
        print("[embed] place.embed_hash 열 없음(0002 적용 전) — 모든 장소를 대상으로 셈")
        cur = conn.execute(SELECT_SQL.format(hash_col="NULL::text"), (city,))
    cols = [d.name for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--dry-run", action="store_true", help="임베딩·쓰기 없이 대상 수·토큰 추정만")
    p.add_argument("--fake", action="store_true", help="Voyage 대신 가짜 임베딩(--fixture와 함께만)")
    p.add_argument("--fixture", action="store_true", help="DB 대신 fixture 36곳(DB 없음, 쓰기 없음)")
    add_city_arg(p)
    args = p.parse_args(argv)
    if args.fake and not args.fixture:
        p.error("--fake는 --fixture와 함께만 쓴다(가짜 벡터를 DB에 쓰지 않게)")

    embedder = embed.FakeEmbedder() if args.fake else None
    model, dim = (embedder.model, embedder.dim) if embedder else (embed.VOYAGE_MODEL, embed.VOYAGE_DIM)
    conn = None
    if args.fixture:
        rows = fixture_rows(args.city)
        if not rows:  # 0곳을 '바뀐 장소 없음'으로 보이지 않게
            p.error(f"--fixture에 {args.city} 장소가 없다(app/fixtures/osaka_places.json)")
    else:
        from app.db import connect
        conn = connect()
        conn.autocommit = True  # 읽기는 바로 끝내고, 쓰기는 배치마다 transaction()으로 커밋
        rows = db_rows(conn, args.city)
    targets = make_targets(rows, model, dim)
    est = sum(estimate_tokens(t.text) for t in targets)
    print(f"[embed] 도시 {args.city} · 모델 {model}({dim}차원) · 장소 {len(rows)}곳 중 대상 {len(targets)}곳 · 추정 토큰 약 {est:,}")
    try:
        if args.dry_run or not targets:
            print("[embed] 임베딩 호출 안 함" + (" (--dry-run)" if args.dry_run else " (바뀐 장소 없음)"))
            return 0
        if embedder is None:
            embedder = embed.VoyageEmbedder(env_value("VOYAGE_API_KEY"), timeout_s=60)
        if conn is None:
            def write(items):  # fixture: 쓰지 않고 센다
                pass
        else:
            def write(items):
                with conn.transaction():
                    for pid, literal, m, h in items:
                        conn.execute(UPDATE_SQL, (literal, m, h, pid))
        done, tokens = asyncio.run(run(targets, embedder, write))
        print(f"[embed] 임베딩 {done}곳 · 실제 토큰 {tokens:,}" + (" (fixture: DB에 쓰지 않음)" if conn is None else " · DB 반영"))
        return 0
    finally:
        if conn is not None:
            conn.close()


if __name__ == "__main__":
    sys.exit(main())
