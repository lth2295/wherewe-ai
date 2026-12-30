-- 회의 준비 조사 (wherewe/docs/PREP_AGENT.md): 지난 할 일·미룬 주제가 지금 어떻게 됐는지 조사하는 실행.
-- 아직 만들지 않은 회의를 준비하는 일이라 meeting_id 가 없다. 어느 모임을 조사했는지는 series 에 남긴다.
-- 결과는 따로 표를 두지 않고 그 실행의 마지막 도구 호출(save_prep) 결과에 남긴다 (gap_todos 와 같다).
ALTER TABLE wherewe_agent_runs ADD COLUMN series text;
ALTER TABLE wherewe_agent_runs DROP CONSTRAINT wherewe_agent_runs_kind_check;
ALTER TABLE wherewe_agent_runs ADD CONSTRAINT wherewe_agent_runs_kind_check
  CHECK (kind IN ('assistant_agent', 'assistant_fixed', 'review', 'answer', 'gap_todos', 'prep_agent', 'prep_fixed'));
CREATE INDEX wherewe_agent_runs_series_idx ON wherewe_agent_runs (series, id) WHERE series IS NOT NULL;
