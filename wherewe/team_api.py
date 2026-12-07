"""팀 AI 서비스(nineouting-ai-service) 코드를 부르는 곳을 여기 한 곳에 모은다.

LLM·검색·저장은 반드시 여기를 거친다 (2026-12 팀 변경에서 이 셋의 모양이 바뀌었다).
회의록 읽기(rag.loaders.minutes)·조각 나누기·server 는 아직 직접 부른다.
무거운 모듈(임베딩 모델, DB)은 쓸 때 불러온다.

  LLM    shared.llm.make_llm(env, "RAG_LLM")  → (LLM, timeout_s). 모델은 RAG_LLM_PROVIDER / RAG_LLM_MODEL
  검색   rag.search.search                    → 문서는 (sourceType, docId) 짝. 회의록은 "minutes"
  저장   rag.store.register / store
"""
import os

from shared.llm import Reply  # noqa: F401  (가짜 모델이 돌려주는 답 모양. 시험에서 쓴다)

MINUTES = "minutes"          # 팀 RAG 의 회의록 sourceType


def make_llm(env=None, **override):
    """RAG_LLM_* 설정으로 (llm, timeout_s). override 로 값 몇 개를 바꿔 쓴다 (예: RAG_LLM_PROVIDER="openai")."""
    from shared.llm import make_llm as _make
    return _make({**(os.environ if env is None else env), **override}, "RAG_LLM")


def connect(url=None):
    from rag.db import connect as _connect
    return _connect(url=url) if url else _connect()


def embedder(threads=2):
    from rag.embedding import E5Embedder
    return E5Embedder(threads=threads)


def search_minutes(conn, emb, workspace_id, doc_ids, query, k):
    """회의록 doc_ids 안에서만 찾는다. 팀 Hit 목록 (doc_id, title, content, score, ...)."""
    from rag.search import search
    return search(conn, emb, workspace_id, [(MINUTES, d) for d in doc_ids], query, k)


def store_minutes(conn, doc_id, version, workspace_id, title, chunks, vectors, embed_model):
    """회의록 한 건을 등록하고 조각을 저장한다. 저장한 조각 수."""
    from rag.store import DocumentMeta, register, store
    register(conn, DocumentMeta(doc_id, version, workspace_id, MINUTES, title))
    return store(conn, MINUTES, doc_id, version, chunks, vectors, embed_model)
