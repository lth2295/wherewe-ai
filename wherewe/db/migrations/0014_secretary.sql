-- 회의 비서 (wherewe/docs/ASSISTANT_AGENT.md): 말로 시킨 일을 하는 실행과, 비서가 미리 만들어 둔 회의.
-- 부탁은 첫 도구 호출(request)에, 제안은 save_proposal 에, 승인해 저장한 결과는 apply 에 남긴다 (표를 따로 두지 않는다).
ALTER TABLE wherewe_agent_runs DROP CONSTRAINT wherewe_agent_runs_kind_check;
ALTER TABLE wherewe_agent_runs ADD CONSTRAINT wherewe_agent_runs_kind_check
  CHECK (kind IN ('assistant_agent', 'assistant_fixed', 'review', 'answer', 'gap_todos', 'prep_agent', 'prep_fixed', 'prep_all', 'secretary'));
-- 시작 전에 서버에 만들어 둔 회의. 화면은 이것만 '예정된 회의'로 받아 온다 (다른 브라우저가 진행 중인 회의도 status 는 new 라서 나눠야 한다)
ALTER TABLE wherewe_meetings ADD COLUMN planned boolean NOT NULL DEFAULT false;
