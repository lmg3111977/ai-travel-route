-- L7 보완(2026-12-09, 민규 요청): 좋아요·아쉬워요를 별점(0.5~5, 반 개 단위)으로 바꾼다. 별점은 rec마다 하나, 첫 값 유지
-- (제출 뒤 바꿀 수 없음, 서버는 INSERT … DO NOTHING). 신고(report)는 그대로.
-- 기존 좋아요·아쉬워요 행은 별점으로 옮길 수 없어 지운다(배포 확인용 시험 행뿐, 2026-12-09).
-- 되돌리기: 새 번호 파일로 stars 열·제약·인덱스를 지우고 kind 제약을 like·dislike·report로 되돌린다(지운 행은 돌아오지 않음).
SET LOCAL lock_timeout = '5s';
DELETE FROM feedback WHERE kind IN ('like', 'dislike');
DROP INDEX IF EXISTS feedback_vote_once;
ALTER TABLE feedback DROP CONSTRAINT feedback_kind_check;  -- 0003 kind 열 CHECK의 자동 이름(없으면 실패해 멈춤)
ALTER TABLE feedback
    ADD COLUMN stars numeric(2,1) CHECK (stars BETWEEN 0.5 AND 5 AND stars * 2 = floor(stars * 2)),
    ADD CONSTRAINT feedback_kind_check CHECK (kind IN ('rating', 'report')),
    ADD CONSTRAINT feedback_stars_only_rating CHECK ((kind = 'rating') = (stars IS NOT NULL));
CREATE UNIQUE INDEX IF NOT EXISTS feedback_rating_once ON feedback (rec_id)
    WHERE kind = 'rating';
