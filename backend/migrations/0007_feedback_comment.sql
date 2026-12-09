-- L7 보완(2026-12-10, 민규 요청): 별점이 3점 이하일 때 받는 글 의견(kind = 'comment').
-- 글(note)은 서버가 정리한 뒤 1~500자(신고 글은 그대로 1~300자). rec마다 한 개, 첫 글 유지(별점과 같음). IP·브라우저 정보는 받지 않는다.
-- 보관은 다른 의견과 같다: rec_log 30일 정리 때 함께 지워진다(ON DELETE CASCADE).
-- 지금 서버(comment를 보내지 않음)는 이 파일을 먼저 적용해도 그대로 돈다. **0007 → 백엔드 → 프론트 순**(새 백엔드를 먼저 내면 글 저장이 503).
-- 되돌리기: comment 행을 지운 뒤(DELETE FROM feedback WHERE kind = 'comment') 새 번호 파일로 아래 제약을 0004·0005 모양으로 되돌리고 인덱스를 지운다.
SET LOCAL lock_timeout = '5s';
ALTER TABLE feedback
    DROP CONSTRAINT feedback_kind_check,
    DROP CONSTRAINT feedback_note_check,      -- 0005 note 열 CHECK의 자동 이름(없으면 실패해 멈춤)
    DROP CONSTRAINT feedback_note_only_other;
ALTER TABLE feedback
    ADD CONSTRAINT feedback_kind_check CHECK (kind IN ('rating', 'report', 'comment')),
    ADD CONSTRAINT feedback_note_len CHECK (note IS NULL OR char_length(note) BETWEEN 1 AND (CASE WHEN kind = 'comment' THEN 500 ELSE 300 END)),
    ADD CONSTRAINT feedback_note_by_kind CHECK (CASE kind WHEN 'comment' THEN note IS NOT NULL
                                                          WHEN 'report' THEN note IS NULL OR reason = 'other'
                                                          ELSE note IS NULL END);
CREATE UNIQUE INDEX IF NOT EXISTS feedback_comment_once ON feedback (rec_id)
    WHERE kind = 'comment';
