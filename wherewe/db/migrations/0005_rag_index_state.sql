-- 서버에서 회의 RAG 색인을 언제 다시 만들지 정하는 기록 (wherewe/meeting_rag/serve.py).
-- 회의 하나에 한 줄. 회의록 문서 버전·발언 수·만드는 법(recipe)이 지금과 다르면 그 회의를 다시 색인한다.
CREATE TABLE wherewe_rag_index_state (
  meeting_id    bigint      PRIMARY KEY REFERENCES wherewe_meetings (id) ON DELETE CASCADE,
  workspace_id  bigint      NOT NULL,
  doc_id        bigint      NOT NULL,          -- 팀 rag_documents.doc_id (회의록)
  doc_version   text        NOT NULL,
  utterances    int         NOT NULL,          -- 색인할 때의 발언 줄 수
  recipe        text        NOT NULL,          -- 임베딩 모델 + 색인 LLM 지시문 번호
  units         int         NOT NULL,
  indexed_at    timestamptz NOT NULL DEFAULT now()
);
