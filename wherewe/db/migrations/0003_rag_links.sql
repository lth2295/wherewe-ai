-- WhereWe 회의 RAG v3: 색인할 때 LLM 으로 뽑은 회의 구조 (wherewe/meeting_rag/links.py)
--   report  할 일 단위 → 나중 회의에서 그 일의 진행을 말한 발언 단위 (status: done/ongoing/assigned/cancelled)
--   reason  결정 단위 → 같은 회의에서 그 결정의 이유·근거를 말한 발언 단위
--   topic   단위 종류. 논의만 하고 정하지 않은 주제 한 건 (요약 글 + 그 논의 발언)
-- 단위를 다시 넣으면(index_meeting) 연결도 같이 지워진다. 그 뒤 link_reports / link_reasons 로 다시 만든다.
ALTER TABLE wherewe_rag_units DROP CONSTRAINT wherewe_rag_units_kind_check;
ALTER TABLE wherewe_rag_units ADD CONSTRAINT wherewe_rag_units_kind_check CHECK (kind IN ('decision', 'todo', 'talk', 'topic'));

CREATE TABLE wherewe_rag_links (
  id              bigserial   PRIMARY KEY,
  workspace_id    bigint      NOT NULL,
  kind            text        NOT NULL CHECK (kind IN ('report', 'reason')),
  from_unit_id    bigint      NOT NULL REFERENCES wherewe_rag_units(id) ON DELETE CASCADE,
  to_unit_id      bigint      NOT NULL REFERENCES wherewe_rag_units(id) ON DELETE CASCADE,
  status          text        CHECK (status IN ('done', 'ongoing', 'assigned', 'cancelled')),
  rank            int         NOT NULL,          -- 한 단위·한 회의 안에서 가장 직접 말한 발언이 0
  prompt_id       text        NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (kind, from_unit_id, to_unit_id)
);

CREATE INDEX wherewe_rag_links_from_idx ON wherewe_rag_links (workspace_id, kind, from_unit_id);
