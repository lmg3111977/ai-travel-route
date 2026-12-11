-- D-087(민규 2026-12-11): 일본 전국 권역. 행정 단위(시 + 정·촌, 정령시 구·도쿄 23구는 합침) 표 jp_unit, 권역 표 region(거점 도시 1곳),
--   권역에 드는 단위 region_unit(링 core·a·b, 거점점에서 일반 열차·버스 90분 안, 단위마다 주 권역 하나)을 만들고
--   장소(place)·내 지도 핀(mymaps_row)에 속한 단위 unit_code 열을 더한다.
-- 값은 scripts/load_regions.py가 seed/jp_units.csv·jp_regions.csv·jp_region_units.csv에서 넣는다(이 파일은 구조만). 다각형은 넣지 않는다.
-- 서버는 이 표들을 읽지 않는다(서비스 여부는 city.active). 백엔드 배포 순서와 무관.
-- 순서: 0010 → 0011(새 거점 city 행, region.hub_city가 가리킴) → load_regions.py.
-- Data API 롤은 못 본다(0003·0006과 같게 RLS + REVOKE). 새 표는 백업에 데이터까지 담는다(개인정보·구글 유래 값 없음).
-- 되돌리기(0011 먼저 되돌린 뒤): ALTER TABLE mymaps_row DROP COLUMN unit_code; ALTER TABLE place DROP COLUMN unit_code;
--   DROP TABLE region_unit, region, jp_unit; DELETE FROM schema_migrations WHERE version = 10;
--   (적용 기록을 지우지 않으면 apply_schema.py가 다시 적용하지 않는다)
SET LOCAL lock_timeout = '5s';  -- 0001~0009와 같게: 열 추가·외래 키가 place·mymaps_row·city에 짧은 잠금을 잡는다
CREATE TABLE IF NOT EXISTS jp_unit (
    code        text PRIMARY KEY CHECK (code ~ '^[0-9]{5}$'),
    pref_code   smallint NOT NULL CHECK (pref_code BETWEEN 1 AND 47),
    name_ja     text NOT NULL,
    name_en     text,                 -- Wikidata 영어 이름(새 거점 코드 만들 때)
    gun_ja      text,                 -- 정·촌의 郡 이름(보고서 시·군 단위 대조용)
    kind        text NOT NULL CHECK (kind IN ('special_wards','designated','core','special','city','town','village')),
    population  integer CHECK (population >= 0),
    size_band   text NOT NULL CHECK (size_band IN ('metro','large','mid','small','town')),
    rep_lat     double precision NOT NULL,
    rep_lng     double precision NOT NULL,   -- 대표점(Wikidata P625 = 대개 청사, 없으면 경계 안 한 점)
    has_station boolean NOT NULL,
    landmass    text NOT NULL
);
CREATE TABLE IF NOT EXISTS region (
    code       text PRIMARY KEY,
    hub_city   text NOT NULL UNIQUE REFERENCES city(code),
    hub_unit   text NOT NULL REFERENCES jp_unit(code),
    kind       text NOT NULL CHECK (kind IN ('bundle','new','island')),
    round      smallint NOT NULL CHECK (round >= 0),   -- 묶음 0, 새 권역은 만든 순서 1~
    hub_score  real,                                    -- 새 권역 거점 점수(묶음은 NULL)
    CHECK (code = hub_city)
);
CREATE TABLE IF NOT EXISTS region_unit (
    region     text NOT NULL REFERENCES region(code),
    unit       text NOT NULL REFERENCES jp_unit(code),
    ring       text NOT NULL CHECK (ring IN ('core','a','b')),
    minutes    smallint NOT NULL CHECK (minutes BETWEEN 0 AND 90),
    basis      text NOT NULL CHECK (basis IN ('model','timetable')),
    is_primary boolean NOT NULL,
    PRIMARY KEY (region, unit)
);
CREATE UNIQUE INDEX IF NOT EXISTS region_unit_one_primary ON region_unit (unit) WHERE is_primary;
ALTER TABLE place      ADD COLUMN IF NOT EXISTS unit_code text REFERENCES jp_unit(code);
ALTER TABLE mymaps_row ADD COLUMN IF NOT EXISTS unit_code text REFERENCES jp_unit(code);
ALTER TABLE jp_unit ENABLE ROW LEVEL SECURITY;
ALTER TABLE region ENABLE ROW LEVEL SECURITY;
ALTER TABLE region_unit ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON jp_unit, region, region_unit FROM anon, authenticated, service_role;  -- 0003·0006과 같게: Data API 롤은 못 봄
