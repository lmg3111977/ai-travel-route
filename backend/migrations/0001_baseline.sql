-- 0001 기준선(L3b): S2a~R5·L1까지의 스키마(4_설계 "S1a~S5 정본 · 데이터", D-040). 이미 적용된 파일이라 고치지 않는다 — 바꿀 것은 새 번호 파일로.
-- 적용: scripts/apply_schema.py(적용 기록 표 schema_migrations). 기준선 표가 이미 다 있는 DB에는 실행 없이 기록만 한다.
-- 되돌리기(데이터까지 지움): DROP TABLE IF EXISTS station, rate_limit, rec_log, place_geo_cache, mymaps_row, place_text, place, city;
-- 규칙: place는 DELETE하지 않는다(active=false, 병합은 merged_into). 구글 데이터는 place_id(영구)와 place_geo_cache(30일)만.

CREATE EXTENSION IF NOT EXISTS postgis WITH SCHEMA extensions;  -- Supabase는 확장을 extensions 스키마에 둔다

CREATE TABLE IF NOT EXISTS city (
    code         text PRIMARY KEY,
    name_ko      text NOT NULL,
    bbox         jsonb NOT NULL,          -- {"min_lat","max_lat","min_lng","max_lng"}
    start_points jsonb NOT NULL           -- {"namba":{"lat","lng"}, "umeda":{"lat","lng"}}
);

CREATE TABLE IF NOT EXISTS place (
    id               text PRIMARY KEY CHECK (id LIKE 'pl\_%'),
    city             text NOT NULL REFERENCES city(code),
    name_ja          text,
    name_en          text,
    name_ko          text,
    geom             geography(Point, 4326),   -- NULL 허용(갤러리 장소는 구글 캐시만, D-038)
    coord_source     text CHECK (coord_source IN ('wikivoyage', 'overture', 'google_cache')),
    theme            text CHECK (theme IN ('sight', 'food', 'cafe')),
    area             text,                     -- 위키보이지·Overture·수동 값만(구글 주소 금지)
    price_band       smallint CHECK (price_band BETWEEN 1 AND 3),
    stay_min         smallint CHECK (stay_min > 0),
    closed_days      smallint[] CHECK (closed_days <@ ARRAY[1,2,3,4,5,6,7]::smallint[]),  -- ISO 1=월~7=일
    enrich_basis     jsonb,                    -- 필드별 'default'|'source'|'knowledge'(enrich_places, 4_설계 정본)
    origin           text NOT NULL CHECK (origin IN ('mymaps', 'wikivoyage', 'overture')),
    is_community_pick boolean NOT NULL DEFAULT false,
    in_wikivoyage    boolean NOT NULL DEFAULT false,
    lesser_known     boolean NOT NULL DEFAULT false,   -- 적재 때 계산(5_구현계획 A-4), S2b 매칭 후 다시 계산
    gers_id          text UNIQUE,
    wikivoyage_key   text UNIQUE,              -- wikidata QID, 없으면 source_url#정규화 이름
    google_place_id  text UNIQUE,
    wikidata_qid     text,
    overture_sources jsonb,                    -- 출처 데이터셋 목록(출처별 라이선스 고지용, D-032)
    merged_into      text REFERENCES place(id),
    active           boolean NOT NULL DEFAULT true,
    updated_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS place_geom_idx ON place USING gist (geom);
CREATE INDEX IF NOT EXISTS place_city_theme_idx ON place (city, theme) WHERE active;

CREATE TABLE IF NOT EXISTS place_text (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    place_id   text NOT NULL REFERENCES place(id),
    source     text NOT NULL CHECK (source IN ('wikivoyage', 'template')),
    lang       text NOT NULL,
    body       text NOT NULL,
    license    text,
    source_url text,
    modified   timestamptz,
    UNIQUE (place_id, source, lang)
);

-- 내 지도(일관갤) 원본 행. description 열 없음(D-031·4_설계 7번). lat·lng는 구글 검색이 끝나면,
-- 늦어도 retrieved_at + 30일에 NULL로 지우고 재적재로 되살리지 않는다(D-038, 적재는 ON CONFLICT DO NOTHING).
CREATE TABLE IF NOT EXISTS mymaps_row (
    map_id       text NOT NULL,
    layer        text NOT NULL,
    name_norm    text NOT NULL,
    name         text NOT NULL,
    source_url   text NOT NULL,
    retrieved_at timestamptz NOT NULL,
    lat          double precision,
    lng          double precision,
    match_status text NOT NULL DEFAULT 'pending'
                 CHECK (match_status IN ('pending', 'matched', 'manual', 'rejected')),
    place_id     text REFERENCES place(id),
    PRIMARY KEY (map_id, layer, name_norm)
);

CREATE TABLE IF NOT EXISTS place_geo_cache (
    google_place_id text PRIMARY KEY,
    lat             double precision NOT NULL,
    lng             double precision NOT NULL,
    fetched_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS rec_log (
    id              uuid PRIMARY KEY,
    created_at      timestamptz NOT NULL DEFAULT now(),
    status          text NOT NULL CHECK (status IN ('running', 'done', 'error')),
    is_test         boolean NOT NULL DEFAULT false,
    conditions      jsonb NOT NULL,
    seed            integer,
    candidate_ids   text[],
    picked_ids      text[],
    result          jsonb,          -- order·picks의 stay_min·intro·badges만(구글 유래 값 금지)
    fallback_reason text,
    model           text,
    prompt_version  text,
    data_release    text,
    latency_ms      integer,
    first_place_ms  integer,
    tokens          jsonb,
    google_calls    integer,
    meta            jsonb
);

-- R5 전철 추정용 역. 출처 Overture base 테마(OSM 유래, ODbL — /attributions에 고지). scripts/build_stations.py가 채운다.
-- 비어 있으면 서버는 역 fixture(app/fixtures/osaka_stations.json)를 쓴다.
CREATE TABLE IF NOT EXISTS station (
    id         text PRIMARY KEY CHECK (id LIKE 'st\_%'),
    city       text NOT NULL REFERENCES city(code),
    name_ja    text NOT NULL,
    name_ko    text,
    geom       geography(Point, 4326) NOT NULL,
    lines      text[] NOT NULL DEFAULT '{}',   -- 노선 이름(모르면 빈 배열 → 환승 여부 모름)
    gers_id    text UNIQUE,
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS station_city_idx ON station (city);

CREATE TABLE IF NOT EXISTS rate_limit (
    key          text NOT NULL,
    window_start timestamptz NOT NULL,
    count        integer NOT NULL DEFAULT 0,
    PRIMARY KEY (key, window_start)
);

-- 오사카 bbox는 S0 집계(내 지도 오사카 48곳)와 같은 범위. scripts/ingest_common.py OSAKA_BBOX와 같아야 한다(시험이 검사).
-- 출발 지점: 난바역·오사카(우메다)역 부근 [제안].
INSERT INTO city (code, name_ko, bbox, start_points) VALUES (
    'osaka', '오사카',
    '{"min_lat": 34.55, "max_lat": 34.78, "min_lng": 135.35, "max_lng": 135.62}',
    '{"namba": {"lat": 34.6664, "lng": 135.5010}, "umeda": {"lat": 34.7025, "lng": 135.4959}}'
) ON CONFLICT (code) DO UPDATE SET name_ko = EXCLUDED.name_ko, bbox = EXCLUDED.bbox,
                                   start_points = EXCLUDED.start_points;

-- L1(D-045): Supabase Data API 롤(anon·authenticated, 그리고 쓰지 않는 service_role)을 모든 테이블에서 막는다. 이 서비스는 Data API를 쓰지 않는다.
-- RLS를 켜고 정책을 두지 않으면 anon·authenticated는 행을 못 본다. 서버 롤 postgres는 bypassrls라 영향 없음(2026-12-07 확인).
-- 기본 권한이 anon에 TRUNCATE·TRIGGER·REFERENCES를 줘 왔으므로 회수하고, 앞으로 만들 테이블에도 안 붙게 한다.
-- supabase_admin이 public에 만드는 객체의 기본 권한은 postgres가 못 바꾼다 → 대시보드에서 Data API를 끄면 완전(민규 콘솔).
-- 되돌리기(2026-12-07 실제 ACL 조회 기준, 독립 검사 작성 — RLS는 TRUNCATE를 막지 못하므로 권한도 되돌려야 원래 상태):
--   BEGIN;
--   ALTER TABLE city DISABLE ROW LEVEL SECURITY; ALTER TABLE place DISABLE ROW LEVEL SECURITY;
--   ALTER TABLE place_text DISABLE ROW LEVEL SECURITY; ALTER TABLE mymaps_row DISABLE ROW LEVEL SECURITY;
--   ALTER TABLE place_geo_cache DISABLE ROW LEVEL SECURITY; ALTER TABLE rec_log DISABLE ROW LEVEL SECURITY;
--   ALTER TABLE rate_limit DISABLE ROW LEVEL SECURITY; ALTER TABLE station DISABLE ROW LEVEL SECURITY;
--   GRANT TRUNCATE, REFERENCES, TRIGGER, MAINTAIN ON ALL TABLES IN SCHEMA public TO anon, authenticated, service_role;
--   ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public GRANT TRUNCATE, REFERENCES, TRIGGER, MAINTAIN ON TABLES TO anon, authenticated, service_role;
--   ALTER DEFAULT PRIVILEGES FOR ROLE postgres GRANT EXECUTE ON FUNCTIONS TO PUBLIC;
--   COMMIT;
-- 적용은 apply_schema.py(한 트랜잭션). RLS 켜기는 테이블 잠금(ACCESS EXCLUSIVE)을 잡으므로 대기는 5초까지만.
SET LOCAL lock_timeout = '5s';
ALTER TABLE city ENABLE ROW LEVEL SECURITY;
ALTER TABLE place ENABLE ROW LEVEL SECURITY;
ALTER TABLE place_text ENABLE ROW LEVEL SECURITY;
ALTER TABLE mymaps_row ENABLE ROW LEVEL SECURITY;
ALTER TABLE place_geo_cache ENABLE ROW LEVEL SECURITY;
ALTER TABLE rec_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE rate_limit ENABLE ROW LEVEL SECURITY;
ALTER TABLE station ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon, authenticated, service_role;
REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM anon, authenticated, service_role;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public REVOKE ALL ON TABLES FROM anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public REVOKE ALL ON SEQUENCES FROM anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public REVOKE ALL ON FUNCTIONS FROM anon, authenticated, service_role;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;  -- 전역 적용(모든 스키마, postgres가 만드는 함수). 스키마별 기본 권한으로는 PUBLIC 기본 EXECUTE를 못 뺀다. 서버는 postgres로만 호출해 영향 없음
