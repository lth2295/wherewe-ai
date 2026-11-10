-- WhereWe 가 새로 만든 표. 접두어 wherewe_ 로 팀의 rag_·minutes_ 표와 겹치지 않는다.
-- 표 모양은 wherewe/agents/tools.py 와 answer3.py 가 실제로 내놓는 값에 맞췄다.
-- 확정 회의록 검색은 팀 rag_documents·rag_chunks 를 그대로 쓰므로 여기에는 표를 만들지 않는다.

-- 회의. workspace_id 는 지금은 1 고정으로 쓰고, 계정 표는 만들지 않는다.
CREATE TABLE wherewe_meetings (
  id             bigserial   PRIMARY KEY,
  workspace_id   bigint      NOT NULL DEFAULT 1,
  series         text,                                       -- 같은 모임의 회의끼리 묶는 이름 (지난 회의록 검색 범위의 재료)
  title          text        NOT NULL,
  meeting_date   date,
  status         text        NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'running', 'paused', 'ended')),
  minutes_doc_id bigint,                                     -- 확정 회의록을 RAG 에 넣은 뒤의 rag_documents.doc_id. 외래키는 걸지 않는다 (RAG 표는 따로 관리)
  started_at     timestamptz,
  ended_at       timestamptz,
  created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX wherewe_meetings_ws_date_idx ON wherewe_meetings (workspace_id, meeting_date);

-- 발언 줄. seq 는 팀 서버가 쓰는 줄 번호와 같다 (근거 줄 번호가 가리키는 값).
CREATE TABLE wherewe_utterances (
  meeting_id bigint NOT NULL REFERENCES wherewe_meetings (id) ON DELETE CASCADE,
  seq        int    NOT NULL,
  start_ms   int,
  end_ms     int,
  speaker    text,
  text       text   NOT NULL,
  PRIMARY KEY (meeting_id, seq)
);

-- 팀 AI 서버가 백엔드로 PUT 하는 결과의 가장 최신 것. 회의마다 종류마다 한 줄.
--   live_summary / agenda_board 는 전체 상태라 version 이 큰 쪽이 이긴다.
--   agenda_classification 은 바뀐 줄만 담아 오므로 줄 번호별로 합쳐서 저장한다.
CREATE TABLE wherewe_boards (
  meeting_id bigint      NOT NULL REFERENCES wherewe_meetings (id) ON DELETE CASCADE,
  kind       text        NOT NULL CHECK (kind IN ('live_summary', 'agenda_classification', 'agenda_board')),
  version    bigint      NOT NULL,
  payload    jsonb       NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (meeting_id, kind)
);

-- 에이전트(또는 고정 순서 파이프라인) 한 번 실행의 기록.
CREATE TABLE wherewe_agent_runs (
  id            bigserial   PRIMARY KEY,
  kind          text        NOT NULL CHECK (kind IN ('assistant_agent', 'assistant_fixed', 'review', 'answer')),
  meeting_id    bigint      REFERENCES wherewe_meetings (id) ON DELETE CASCADE,   -- 질문 답변은 회의 없이도 올 수 있다
  status        text        NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'done', 'failed')),
  model         text,
  llm_calls     int         NOT NULL DEFAULT 0,
  tool_calls    int         NOT NULL DEFAULT 0,
  input_tokens  int,
  output_tokens int,
  stop_reason   text,                                        -- finished / call_limit / error / fake 등
  error         text,
  started_at    timestamptz NOT NULL DEFAULT now(),
  finished_at   timestamptz
);
CREATE INDEX wherewe_agent_runs_meeting_idx ON wherewe_agent_runs (meeting_id, id);

-- 실행 중 도구 호출 하나하나. 입력과 결과를 그대로 남겨서 나중에 왜 그랬는지 볼 수 있게 한다.
CREATE TABLE wherewe_tool_calls (
  id         bigserial   PRIMARY KEY,
  run_id     bigint      NOT NULL REFERENCES wherewe_agent_runs (id) ON DELETE CASCADE,
  step       int         NOT NULL,
  tool       text        NOT NULL,
  input      jsonb       NOT NULL DEFAULT '{}'::jsonb,
  result     jsonb,
  error      text,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (run_id, step)
);

-- ① 이 낸 알림. 문구는 "달라 보여요 + 근거" 규칙을 코드(emit_alert)가 이미 걸러서 온다.
CREATE TABLE wherewe_alerts (
  id             bigserial   PRIMARY KEY,
  meeting_id     bigint      NOT NULL REFERENCES wherewe_meetings (id) ON DELETE CASCADE,
  run_id         bigint      REFERENCES wherewe_agent_runs (id) ON DELETE SET NULL,
  kind           text        NOT NULL CHECK (kind IN ('missing_owner_or_due', 'conflict', 'carry_over', 'weak_evidence')),
  text           text        NOT NULL,
  evidence_seqs  int[]       NOT NULL CHECK (cardinality(evidence_seqs) > 0),
  reason         text        NOT NULL,
  item_id        text,                                       -- 보드의 할 일·결정 항목 id
  past_ref       text,                                       -- 충돌일 때 근거가 된 지난 회의록 줄
  missing        text[],                                     -- 비어 있다고 알린 칸 (owner, due)
  at_seq         int,                                        -- 알림을 낸 시점의 줄 번호
  created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX wherewe_alerts_meeting_idx ON wherewe_alerts (meeting_id, id);

-- ① 이 보류한 건 (schedule_recheck). after_seq 줄 이후에 다시 본다.
CREATE TABLE wherewe_rechecks (
  id             bigserial   PRIMARY KEY,
  meeting_id     bigint      NOT NULL REFERENCES wherewe_meetings (id) ON DELETE CASCADE,
  run_id         bigint      REFERENCES wherewe_agent_runs (id) ON DELETE SET NULL,
  item_id        text        NOT NULL,
  after_seq      int         NOT NULL CHECK (after_seq >= 0),
  reason         text        NOT NULL,
  created_at_seq int,
  created_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (meeting_id, item_id)
);

-- ② 마무리 확인 목록. 문장은 쓰지 않고 "무엇을 왜 확인할지"만 담는다 (save_review_list 의 모양).
CREATE TABLE wherewe_review_items (
  id            bigserial   PRIMARY KEY,
  meeting_id    bigint      NOT NULL REFERENCES wherewe_meetings (id) ON DELETE CASCADE,
  run_id        bigint      REFERENCES wherewe_agent_runs (id) ON DELETE SET NULL,
  kind          text        NOT NULL DEFAULT '',
  target        text        NOT NULL,
  why           text        NOT NULL,
  evidence_seqs int[]       NOT NULL DEFAULT '{}',
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX wherewe_review_items_meeting_idx ON wherewe_review_items (meeting_id, run_id);

-- 세 칸 답변 (meeting / past / general). 코드가 버린 칸은 notes 에 이유가 남는다.
CREATE TABLE wherewe_answers (
  id           bigserial   PRIMARY KEY,
  workspace_id bigint      NOT NULL DEFAULT 1,
  meeting_id   bigint      REFERENCES wherewe_meetings (id) ON DELETE CASCADE,
  run_id       bigint      REFERENCES wherewe_agent_runs (id) ON DELETE SET NULL,
  question     text        NOT NULL,
  status       text        NOT NULL CHECK (status IN ('answered', 'not_found', 'failed')),
  meeting_box  jsonb,                                        -- {text, cites}
  past_box     jsonb,                                        -- {text, cites}
  general_box  jsonb,                                        -- {text, mark}
  notes        jsonb       NOT NULL DEFAULT '[]'::jsonb,
  error_code   text,
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX wherewe_answers_ws_idx ON wherewe_answers (workspace_id, id);
