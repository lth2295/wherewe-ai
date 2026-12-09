"""팀 AI 서비스(nineouting-ai-service) 코드를 부르는 곳을 여기 한 곳에 모은다.

LLM·검색·저장은 반드시 여기를 거친다 (2026-12 팀 변경에서 이 셋의 모양이 바뀌었다).
회의록 읽기(rag.loaders.minutes)·조각 나누기·server 는 아직 직접 부른다.
무거운 모듈(임베딩 모델, DB)은 쓸 때 불러온다.

  LLM    shared.llm.make_llm(env, "RAG_LLM")  → (LLM, timeout_s). 모델은 RAG_LLM_PROVIDER / RAG_LLM_MODEL
  검색   rag.search.search                    → 문서는 (sourceType, docId) 짝. 회의록은 "minutes"
  저장   rag.store.register / store
  접수   rag.jobs.submit                      → 팀 작업자가 조각·임베딩 뒤 callbackUrl 로 결과를 알린다 (확정 회의록 넣기)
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


def check_minutes(minutes):
    """팀 확정 회의록 형식(formatVersion 1.0) 검사. 틀리면 팀 IngestError."""
    from rag.loaders.minutes import check_format
    return check_format(minutes)


def submit_minutes(doc_id, version, workspace_id, title, minutes, callback_url, conn=None):
    """확정 회의록 하나를 팀 RAG 접수 대기열에 넣는다 (팀 POST /internal/rag/documents 와 같은 일).
    팀 작업자가 처리한 뒤 callback_url 로 {docId, docVersion, status: ready|failed, errorCode, chunkCount} 를 보낸다.
    돌려주는 값: {"enqueued": 새로 작업을 넣었는지, "ignored": 팀에 더 높은 버전이 있어 무시됨, "status": 팀 문서 상태}.
    같은 버전을 다시 보내면 팀은 작업을 넣지 않고 콜백도 보내지 않는다 (enqueued=False, status 는 지금 상태, 예: ready).
    콜백 주소 허용 목록은 팀 설정 RAG_CALLBACK_ALLOWED_HOSTS."""
    from rag.jobs import IngestRequest, submit
    from rag.loaders.minutes import check_format, meeting_time
    from rag.store import DocumentMeta
    from shared.callback import allowed_hosts_from_env
    check_format(minutes)
    doc = DocumentMeta(doc_id, str(version), workspace_id, MINUTES, title, meeting_started_at=meeting_time(minutes))
    req = IngestRequest(doc, callback_url, minutes=minutes)
    allowed = allowed_hosts_from_env(os.environ, "RAG_CALLBACK_ALLOWED_HOSTS")
    def run(c):
        r = submit(c, req, allowed)
        return {"enqueued": r.enqueue, "ignored": r.ignored, "status": r.status}
    if conn is not None:
        return run(conn)
    with connect() as c:
        return run(c)


def team_settled(registry, publisher, meeting_id):
    """팀 서버가 이 회의의 종료 처리와 결과 전송을 다 끝냈나 (회의록 초안을 마지막 보드로 만들려고 화면이 묻는다).
    팀 registry·publisher 의 상태를 읽기만 한다. 팀 /status 의 queued 는 qsize 라 처리 중인 일감을 세지 않아서,
    종료 처리(요약·분류·보드 마무리, 30초 안팎)가 도는 동안에도 0 이 된다. 여기서는 처리 중인 것까지 센다:
      - 종료 처리를 마친 시각(ended_at)이 있고, 두 대기열에 끝나지 않은 일감이 없고
      - publisher 에 이 회의의 보낼 것이 없고, 지금 보내는 중이 아니면 끝난 것이다.
    팀 서버가 모르는 회의(서버를 다시 켰거나 정리됨)는 기다릴 것이 없으므로 끝난 것으로 본다."""
    m = registry.meetings.get(str(meeting_id))
    if m is None:
        return True
    if m.ended_at is None or m.queue.unfinished_tasks or m.terms_queue.unfinished_tasks:
        return False
    if publisher is None:
        return True
    with publisher.cond:
        pending = any(str(k[0]) == str(meeting_id) for k in list(publisher.pending))
        return not pending and not publisher.busy
