-- D-068: 폐업 신고 장소를 매일 작업이 구글 businessStatus로 확인한 결과(우리 판단)만 남긴다. 구글 값 자체는 저장하지 않는다(D-025).
-- outcome: kept(영업 중·그대로) · deactivated(영구 폐업 → place.active=false) · hidden_temp(임시 휴업 → active=false, 30일 뒤 재확인)
--          · gone(구글 404, 사람 판단) · no_google_id(확인 불가, 사람 판단).
-- 확인 뒤 30일 안 같은 장소 신고로는 다시 확인하지 않는다(app/jobs.py REPORT_TARGETS_SQL). rec_log와 무관해 30일 정리 뒤에도 남는다.
-- 백업: 데이터 포함(개인정보·구글 유래 값 없음, tests/test_backup.py DATA_TABLES).
-- 되돌리기(기록까지 지움): DROP TABLE IF EXISTS place_check; — 이 작업이 끈 장소는 매일 작업 로그의 status_changed 목록으로 active=true 되돌림.
CREATE TABLE IF NOT EXISTS place_check (
    place_id   text PRIMARY KEY REFERENCES place(id),
    checked_at timestamptz NOT NULL DEFAULT now(),
    outcome    text NOT NULL CHECK (outcome IN ('kept', 'deactivated', 'hidden_temp', 'gone', 'no_google_id')),
    reported_again boolean NOT NULL DEFAULT false  -- 확인 뒤 다시 폐업 신고됨(신고 행은 30일 뒤 지워져도 표시는 남음)
);
-- L1과 같게: Data API 롤은 못 본다(서버 롤 postgres만 씀).
ALTER TABLE place_check ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON place_check FROM anon, authenticated, service_role;
