"""세 칸 답변을 진짜로 하는 AI 자리. ①·②는 아직 가짜(FakeAI)를 그대로 쓰고, ask 만 바꾼다.

흐름 (고정 순서):
  1. 지금까지의 발언과 최신 안건 보드를 DB 에서 읽는다
  2. 지난 회의록 검색 — 같은 모임(series)에서 앞선 회의 중 회의록 문서가 이어진 것만 (store.earlier_minutes)
  3. 모델을 한 번 불러 answer3 가 세 칸을 만들고 칸마다 근거를 검사한다
  4. 답변은 wherewe_answers, 실행 한 번은 wherewe_agent_runs, 읽기·검색은 wherewe_tool_calls 에 남긴다

모델과 검색은 밖에서 끼워 넣을 수 있다 (시험용). 안 끼우면 팀 rag 설정을 쓴다:
  모델  RAG_LLM_PROVIDER / RAG_LLM_MODEL / 키 (rag.llm.make_llm)
  검색  팀 rag.search (pgvector). 질문 임베딩 모델을 처음 쓸 때 불러온다
"""
import logging
import os

from . import store
from .slots import FakeAI
from ..agents.answer3 import answer3
from ..agents.agent1 import _board_brief

log = logging.getLogger("wherewe.ask")
TOP_K = 5


class _Counting:
    """모델 호출 수와 토큰을 센다. answer3 는 글만 받으므로 실행 기록에 쓸 숫자를 여기서 모은다."""

    def __init__(self, llm):
        self.llm, self.calls, self.input_tokens, self.output_tokens = llm, 0, 0, 0

    def generate(self, system, user, timeout_s):
        self.calls += 1
        r = self.llm.generate(system, user, timeout_s)
        self.input_tokens += getattr(r, "input_tokens", None) or 0
        self.output_tokens += getattr(r, "output_tokens", None) or 0
        return r


def default_llm():
    from rag.llm import make_llm
    return make_llm(os.environ)


class RagSearch:
    """팀 rag.search 로 지난 회의록 조각을 찾는다. vector 형을 등록한 별도 연결을 처음 쓸 때 열어 재사용한다."""

    def __init__(self, url=None):
        self.url, self.conn, self.embedder = url, None, None

    def __call__(self, workspace_id, docs, query, k=TOP_K):
        from rag.search import search
        if self.conn is None or self.conn.closed:
            from rag.db import connect
            from ..db.db import database_url
            self.conn = connect(url=self.url or database_url())
        if self.embedder is None:
            from rag.embedding import E5Embedder
            self.embedder = E5Embedder(threads=2)
        label = {d["docId"]: f"{d['title']} ({d['meetingDate']})" if d["meetingDate"] else d["title"] for d in docs}
        hits = search(self.conn, self.embedder, workspace_id, [d["docId"] for d in docs], query, k)
        return [{"doc": h.doc_id, "title": label.get(h.doc_id, h.title), "text": h.content, "score": round(h.score, 3)}
                for h in hits]


class RealAI(FakeAI):
    """ask 만 진짜. assistant·review 는 FakeAI 의 시험용 응답이 그대로 남아 있다."""

    def __init__(self, llm=None, timeout_s=None, search=None):
        self._llm, self._timeout, self.search = llm, timeout_s, search or RagSearch()
        self.model = os.environ.get("RAG_LLM_MODEL") or "unset"

    def _model(self):
        if self._llm is None:
            self._llm, t = default_llm()
            self._timeout = self._timeout or t
        return self._llm, self._timeout or 40.0

    def ask(self, conn, question, meeting_id=None, workspace_id=1):
        run_id = store.start_run(conn, "answer", meeting_id, self.model)
        step, tool_calls, notes = 0, 0, []

        def log_tool(tool, inp, res=None, error=None):
            nonlocal step, tool_calls
            step += 1
            tool_calls += 1
            store.log_tool_call(conn, run_id, step, tool, inp, res, error)

        lines, brief, docs, hits = [], "", [], []
        if meeting_id is not None:
            b = store.get_board(conn, meeting_id, "agenda_board")
            try:
                brief = _board_brief(b["payload"]) if b else ""
            except (KeyError, TypeError, AttributeError):
                brief, notes = "", notes + ["보드 모양을 읽지 못해 보드 없이 답함"]
            log_tool("get_board", {}, {"found": bool(b), "version": b["version"] if b else None})
            lines = [{"seq": u["seq"], "text": u["text"]} for u in store.utterances(conn, meeting_id, limit=100000)]
            log_tool("get_utterances", {"all": True}, {"count": len(lines)})
            docs = store.earlier_minutes(conn, meeting_id)
        if docs:
            try:
                hits = self.search(workspace_id, docs, question, TOP_K)
                log_tool("search_past_minutes", {"query": question, "docIds": [d["docId"] for d in docs], "k": TOP_K},
                         {"count": len(hits), "docs": [h["doc"] for h in hits], "scores": [h["score"] for h in hits]})
            except Exception as e:                      # 검색이 실패해도 회의 칸은 답할 수 있다
                log.error("지난 회의록 검색 실패 run=%s error=%s", run_id, type(e).__name__)
                log_tool("search_past_minutes", {"query": question}, None, type(e).__name__)
                notes.append("지난 회의록 검색에 실패해 회의 내용만으로 답함")

        counter = None
        try:
            llm, timeout = self._model()
            counter = _Counting(llm)
            result = answer3(counter, question, brief, lines, hits, timeout)
        except Exception as e:                          # 설정 오류·모델 오류(answer3 가 다시 올린 RuntimeError 포함)
            log.error("답변 실패 run=%s error=%s", run_id, type(e).__name__)
            result = {"status": "failed", "errorCode": type(e).__name__, "meeting": None, "past": None, "general": None, "notes": []}
        result["notes"] = notes + list(result.get("notes") or [])
        answer_id = store.add_answer(conn, question, result, meeting_id=meeting_id, run_id=run_id, workspace_id=workspace_id)
        failed = result["status"] == "failed"
        store.finish_run(conn, run_id, "failed" if failed else "done", "error" if failed else "finished",
                         llm_calls=counter.calls if counter else 0, tool_calls=tool_calls,
                         error=result.get("errorCode") if failed else None,
                         input_tokens=counter.input_tokens if counter else None,
                         output_tokens=counter.output_tokens if counter else None)
        return {"answerId": answer_id, "runId": run_id, "status": result["status"]}
