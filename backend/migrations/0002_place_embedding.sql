-- R1(D-056·D-058): 장소 벡터. 한 장소 = 한 벡터(입력 = 이름·테마·동네 + 위키보이지 글, app/embed.py place_text).
-- place_text가 아니라 place에 두는 이유: place_text는 출처·언어별 행이라 장소마다 0~2행이고, 벡터는 장소마다 하나다.
-- embedding_model·embed_hash: 모델·차원이 같고 입력 문장이 같으면 다시 임베딩하지 않는다(scripts/embed_texts.py).
-- 차원 1024 = voyage-4 기본(2026-12-07 docs.voyageai.com 확인).
-- 인덱스 없음: 활성 장소 124곳이라 서버가 벡터를 메모리에 올려 전수 비교한다(수천 곳을 넘으면 HNSW 검토).
-- 되돌리기: ALTER TABLE place DROP COLUMN IF EXISTS embedding, DROP COLUMN IF EXISTS embedding_model,
--            DROP COLUMN IF EXISTS embed_hash;  DROP EXTENSION IF EXISTS vector;  (다른 곳이 vector를 쓰지 않을 때)
SET LOCAL lock_timeout = '5s';  -- 열 추가는 짧은 테이블 잠금을 잡는다(NULL 열이라 행을 다시 쓰지 않음)
CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions;  -- Supabase는 확장을 extensions 스키마에 둔다(0001 postgis와 같음)
ALTER TABLE place
    ADD COLUMN IF NOT EXISTS embedding       vector(1024),
    ADD COLUMN IF NOT EXISTS embedding_model text,
    ADD COLUMN IF NOT EXISTS embed_hash      text;
