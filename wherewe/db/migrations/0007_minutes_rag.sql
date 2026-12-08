-- 확정 회의록을 팀 RAG 에 넣은 상태. 넣기가 끝나면(콜백 ready) wherewe_meetings.minutes_doc_id 가 채워진다.
--   sent      팀 RAG 접수 대기열에 넣음 (처리 기다리는 중)
--   ready     팀이 조각·임베딩까지 끝냄 → 다음 회의의 지난 회의록 검색 대상
--   failed    팀 처리 실패 (rag_error 에 팀 오류 코드)
--   not_sent  보내지 못함 (RAG 꺼짐, 콜백 주소 없음, 접수 오류. rag_error 에 이유)
ALTER TABLE wherewe_minutes
  ADD COLUMN rag_status text CHECK (rag_status IN ('sent', 'ready', 'failed', 'not_sent')),
  ADD COLUMN rag_error  text,
  ADD COLUMN rag_at     timestamptz;
