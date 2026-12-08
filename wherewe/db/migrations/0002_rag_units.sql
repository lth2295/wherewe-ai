-- WhereWe 회의 RAG 색인 (wherewe/meeting_rag). 팀 rag_chunks 와 따로 둔다.
-- 단위: 결정 한 건(decision), 할 일 한 건(todo), 발언 한 줄(talk)
-- vector 확장은 팀 rag 마이그레이션이 이미 만든다. 없으면 여기서 만든다.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE wherewe_rag_units (
  id            bigserial   PRIMARY KEY,
  workspace_id  bigint      NOT NULL,
  meeting_id    bigint      NOT NULL,
  meeting_date  date        NOT NULL,
  kind          text        NOT NULL CHECK (kind IN ('decision', 'todo', 'talk')),
  text          text        NOT NULL,          -- 검색 결과로 돌려주는 글
  embed_text    text        NOT NULL,          -- 임베딩한 글 (회의 날짜·주제, 앞 발언을 붙임)
  owner         text,                          -- todo 담당 (미정이면 NULL)
  due           date,                          -- todo 기한 (미정이면 NULL)
  is_open       boolean     NOT NULL DEFAULT false,   -- todo 가 회의록의 미완료 안건에도 있음
  speaker       text,                          -- talk 말한 사람
  source        jsonb       NOT NULL,          -- 회의록 줄 {"lines": [["결정 사항", 0]]} 또는 발언 {"utterances": ["A2-u018"]}
  embed_model   text        NOT NULL,
  embedding     vector(384) NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX wherewe_rag_units_scope_idx ON wherewe_rag_units (workspace_id, meeting_id);
