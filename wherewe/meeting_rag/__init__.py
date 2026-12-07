"""WhereWe 회의 RAG. 결정·할 일·발언 단위로 색인하고, 질문의 회의 순서·날짜·사람·종류를 읽어 찾는다.

  units.py   회의록·발언 → 색인 단위 (DB 없이)
  query.py   질문 → 검색 조건 (규칙, LLM 없음)
  index.py   wherewe_rag_units 표에 넣고 찾기

팀 RAG(rag/)와 따로 돈다. 임베딩 모델만 팀 것을 쓴다. 평가: wherewe/eval/retrieval_eval.py --retriever own
"""
