-- WhereWe 회의 RAG v4: 결정 사이 연결 (wherewe/meeting_rag/links.py DecisionLinker)
--   supersede  지난 회의의 결정·할 일 단위 → 그것을 바꾸거나 없앤 나중 회의의 결정 단위
ALTER TABLE wherewe_rag_links DROP CONSTRAINT wherewe_rag_links_kind_check;
ALTER TABLE wherewe_rag_links ADD CONSTRAINT wherewe_rag_links_kind_check CHECK (kind IN ('report', 'reason', 'supersede'));
