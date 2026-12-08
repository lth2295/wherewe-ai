-- ① 회의 중 도우미가 후보마다 내린 판단 (알림 / 보류 / 안 함)과 이유.
-- 알림은 wherewe_alerts, 보류는 wherewe_rechecks 에도 따로 남지만, '안 함'으로 거른 판단은 여기에만 남는다.
-- 화면 "AI가 한 일 보기"(E1)와 "너무 자주 끼어드는지, 놓치는지"를 읽는 데 쓴다. ② 는 이 표를 읽지 않는다.
CREATE TABLE wherewe_assistant_decisions (
  id           bigserial   PRIMARY KEY,
  meeting_id   bigint      NOT NULL REFERENCES wherewe_meetings (id) ON DELETE CASCADE,
  run_id       bigint      REFERENCES wherewe_agent_runs (id) ON DELETE SET NULL,
  item_key     text        NOT NULL,                       -- todo@3, dp@12, scan@40 (agents/agent1 의 후보 이름)
  item_type    text        NOT NULL CHECK (item_type IN ('todo', 'decision', 'scan', 'other')),
  item_text    text,                                       -- 판단한 보드 항목 글 (할 일·결정). 찾지 못하면 비움
  decision     text        NOT NULL CHECK (decision IN ('알림', '보류', '안 함')),
  reason       text        NOT NULL DEFAULT '',
  at_seq       int,                                        -- 판단한 시점까지 들어온 줄 번호
  final        boolean     NOT NULL DEFAULT false,         -- 회의가 끝난 뒤 마무리 판단
  tool_calls   int         NOT NULL DEFAULT 0,
  model_error  boolean     NOT NULL DEFAULT false,
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX wherewe_assistant_decisions_meeting_idx ON wherewe_assistant_decisions (meeting_id, id);
