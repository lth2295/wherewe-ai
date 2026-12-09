-- 팀 보드 빈틈 메우기 2단계 (wherewe/docs/GAP_TODOS.md): 회의 끝에 보드에 없는 할 일을 찾는 실행.
-- 찾은 할 일은 따로 표를 두지 않고 그 실행의 마지막 도구 호출(save_gap_todos) 결과에 남긴다. 화면은 회의록 초안을 만들 때 한 번 읽는다.
ALTER TABLE wherewe_agent_runs DROP CONSTRAINT wherewe_agent_runs_kind_check;
ALTER TABLE wherewe_agent_runs ADD CONSTRAINT wherewe_agent_runs_kind_check
  CHECK (kind IN ('assistant_agent', 'assistant_fixed', 'review', 'answer', 'gap_todos'));
