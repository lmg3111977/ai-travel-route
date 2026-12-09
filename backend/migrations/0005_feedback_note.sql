-- L7 보완(2026-12-09, 민규 요청): 장소 신고에서 '그 밖의 문제'를 고르면 사용자가 글을 적을 수 있다.
-- 글(note)은 reason = 'other' 신고에만, 서버가 정리한 뒤 1~300자(빈 글은 NULL). IP·브라우저 정보는 여전히 받지 않는다.
-- 보관은 다른 의견과 같다: rec_log 30일 정리 때 함께 지워지고(ON DELETE CASCADE), 백업에는 구조만 들어간다.
-- 비어 있어도 되는 열이라 이 파일을 먼저 적용해도 지금 서버(글을 쓰지 않음)는 그대로 돈다.
-- 되돌리기(글까지 지움): 새 번호 파일로 ALTER TABLE feedback DROP CONSTRAINT feedback_note_only_other, DROP COLUMN note;
SET LOCAL lock_timeout = '5s';
ALTER TABLE feedback
    ADD COLUMN note text CHECK (char_length(note) BETWEEN 1 AND 300),
    ADD CONSTRAINT feedback_note_only_other CHECK (note IS NULL OR (kind = 'report' AND reason = 'other'));
