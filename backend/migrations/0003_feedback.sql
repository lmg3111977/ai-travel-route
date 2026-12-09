-- L7(D-061): 결과 화면 의견. 좋아요·아쉬워요(rec마다 한 표, 나중 표가 앞 표를 바꿈)와 장소 신고(rec·장소마다 한 행, 나중 사유가 앞 사유를 바꿈).
-- 저장은 추천 번호·종류·장소 ID·사유 코드·시각뿐. IP·자유 글·브라우저 정보는 받지도 저장하지도 않는다(개인정보처리방침 1절).
-- rec_log를 지우면(매일 작업 30일 정리) 같이 지워진다(ON DELETE CASCADE). 백업에는 데이터 없이 구조만 넣는다(rec_log와 같음).
-- 되돌리기(데이터까지 지움): DROP TABLE IF EXISTS feedback;
SET LOCAL lock_timeout = '5s';  -- 외래 키가 rec_log에 짧은 잠금을 잡는다
CREATE TABLE IF NOT EXISTS feedback (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    rec_id     uuid NOT NULL REFERENCES rec_log(id) ON DELETE CASCADE,
    kind       text NOT NULL CHECK (kind IN ('like', 'dislike', 'report')),
    place_id   text CHECK (place_id LIKE 'pl\_%'),
    reason     text CHECK (reason IN ('closed', 'location', 'intro', 'other')),
    created_at timestamptz NOT NULL DEFAULT now(),
    CHECK ((kind = 'report') = (place_id IS NOT NULL AND reason IS NOT NULL)),
    CHECK (kind = 'report' OR (place_id IS NULL AND reason IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS feedback_vote_once ON feedback (rec_id)
    WHERE kind IN ('like', 'dislike');
CREATE UNIQUE INDEX IF NOT EXISTS feedback_report_once ON feedback (rec_id, place_id)
    WHERE kind = 'report';
-- L1과 같게: Data API 롤은 못 본다(서버 롤 postgres만 씀). 기본 권한 회수는 0001이 앞으로 만들 테이블에도 걸어 두었다.
ALTER TABLE feedback ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON feedback FROM anon, authenticated, service_role;
