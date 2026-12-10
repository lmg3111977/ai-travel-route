-- 3차 T1-2(도쿄 + 국가 확장 준비, D-060 ⑤): city 표에 나라·시간대·통화·현지어·활성 열을 더하고 도쿄를 비활성으로 넣는다.
-- active = 서비스 중인 도시(GET /api/cities·요청 검사). 도쿄는 데이터 적재·확인이 끝날 때까지 false(요청은 422).
-- 도쿄 bbox·start_points는 scripts/ingest_common.py CITIES["tokyo"]와 같아야 한다(시험이 검사). jsonb라 키 순서는 DB가 정함.
-- 순서: **백엔드 → 0008**. 옛 백엔드는 city 표를 전부 읽어 0008 뒤에는 비활성 도쿄까지 도시 목록에 내보낸다. 새 백엔드는
--   확장 열이 없으면(0008 전) 옛 질의로 읽으므로(repo.DbRepository.cities) 먼저 배포해도 된다. 적재 스크립트의 --city tokyo
--   (place·station의 city 외래키)는 이 파일 뒤에만 된다.
-- 도쿄 켜기(데이터 확인 뒤, 민규 승인): UPDATE city SET active = true WHERE code = 'tokyo'; (서버는 도시 목록을 프로세스당 한 번
--   읽으므로 새 리비전 배포나 재시작 뒤 반영)
-- 되돌리기: 도쿄 장소·역이 없을 때만 DELETE FROM city WHERE code = 'tokyo'; 그다음
--   ALTER TABLE city DROP COLUMN active, DROP COLUMN local_lang, DROP COLUMN currency, DROP COLUMN timezone, DROP COLUMN country_code;
SET LOCAL lock_timeout = '5s';
ALTER TABLE city
    ADD COLUMN IF NOT EXISTS country_code text NOT NULL DEFAULT 'JP',
    ADD COLUMN IF NOT EXISTS timezone text NOT NULL DEFAULT 'Asia/Tokyo',
    ADD COLUMN IF NOT EXISTS currency text NOT NULL DEFAULT 'JPY',
    ADD COLUMN IF NOT EXISTS local_lang text NOT NULL DEFAULT 'ja',
    ADD COLUMN IF NOT EXISTS active boolean NOT NULL DEFAULT false;
UPDATE city SET active = true WHERE code = 'osaka';

INSERT INTO city (code, name_ko, bbox, start_points, country_code, timezone, currency, local_lang, active) VALUES (
    'tokyo', '도쿄',
    '{"min_lat": 35.53, "max_lat": 35.82, "min_lng": 139.56, "max_lng": 139.92}',
    '{"shinjuku": {"lat": 35.6896, "lng": 139.7006}, "shibuya": {"lat": 35.6580, "lng": 139.7016}, "tokyo": {"lat": 35.6812, "lng": 139.7671}, "asakusa": {"lat": 35.7148, "lng": 139.7967}}',
    'JP', 'Asia/Tokyo', 'JPY', 'ja', false
) ON CONFLICT (code) DO NOTHING;
