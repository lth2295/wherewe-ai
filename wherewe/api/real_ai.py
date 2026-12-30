"""진짜 AI 자리. 켠 것만 진짜로 하고 나머지는 FakeAI 그대로다.
  ask    세 칸 답변   (WHEREWE_ASK=real)
  review ② 마무리 확인 (WHEREWE_REVIEW=real). ① 은 아직 가짜
  prep   회의 준비 조사 (WHEREWE_PREP=real, 방식 WHEREWE_PREP_MODE=all|fixed|agent)
  secretary  회의 비서 (WHEREWE_SECRETARY=real, 방식 WHEREWE_SECRETARY_MODE=agent|fixed)

흐름 (고정 순서):
  1. 지금까지의 발언과 최신 안건 보드를 DB 에서 읽는다
  2. 지난 회의록 검색 — 같은 모임(series)에서 앞선 회의 중 회의록 문서가 이어진 것만 (store.earlier_minutes)
  3. 모델을 한 번 불러 answer3 가 세 칸을 만들고 칸마다 근거를 검사한다
  4. 답변은 wherewe_answers, 실행 한 번은 wherewe_agent_runs, 읽기·검색은 wherewe_tool_calls 에 남긴다

모델과 검색은 밖에서 끼워 넣을 수 있다 (시험용). 안 끼우면 팀 rag 설정을 쓴다:
  모델  RAG_LLM_PROVIDER / RAG_LLM_MODEL / 키 (wherewe/team_api.py)
  검색  팀 rag.search (pgvector, wherewe/team_api.py). 질문 임베딩 모델을 처음 쓸 때 불러온다
        세 칸 답변만 ask_search 로 바꿔 끼울 수 있다 (회의 RAG: wherewe/meeting_rag/serve.py). ② 는 search 를 그대로 쓴다
        검색이 LLM 을 쓰면(회의 RAG 의 색인·질문 읽기) 그 호출·토큰도 실행 기록에 더한다
"""
import logging
import os
import threading

from . import store
from .slots import FakeAI
from ..agents.answer3 import PROMPT_VERSION as ASK_PROMPT, answer3
from ..agents.answer_agent import answer_agent
from ..agents.agent1 import _board_brief
from ..agents.agent2 import review as agent2_review
from ..agents.gap_todos import PROMPT_VERSION as GAP_PROMPT, find_gap_todos
from ..agents.prep_agent import PROMPT_VERSION as PREP_PROMPT, Prep, agenda, pick
from ..agents.desk import Desk
from ..agents.secretary import PROMPT_VERSION as SECRETARY_PROMPT, Secretary
from ..agents.tools import Toolbox

log = logging.getLogger("wherewe.ask")
TOP_K = 5
PREP_ALL_CHARS = 60_000      # 준비 조사 all 방식이 한 번에 읽는 발언 글자 수 상한 (약 3만 6천 토큰). 넘으면 fixed 로 한다


class _Counting:
    """모델 호출 수와 토큰을 센다. answer3 는 글만 받으므로 실행 기록에 쓸 숫자를 여기서 모은다."""

    def __init__(self, llm):
        self.llm, self.calls, self.input_tokens, self.output_tokens, self._n = llm, 0, 0, 0, threading.Lock()

    def generate(self, system, user, timeout_s):
        with self._n:
            self.calls += 1
        r = self.llm.generate(system, user, timeout_s)
        with self._n:                                    # 회의 준비 조사는 여러 개를 같이 부른다
            self.input_tokens += getattr(r, "input_tokens", None) or 0
            self.output_tokens += getattr(r, "output_tokens", None) or 0
        return r


def default_llm():
    from ..team_api import make_llm
    return make_llm()


class RagSearch:
    """팀 rag.search 로 지난 회의록 조각을 찾는다. vector 형을 등록한 별도 연결을 처음 쓸 때 열어 재사용한다."""

    def __init__(self, url=None):
        self.url, self.conn, self.embedder = url, None, None

    def __call__(self, workspace_id, docs, query, k=TOP_K):
        from ..team_api import connect, embedder, search_minutes
        if self.conn is None or self.conn.closed:
            from ..db.db import database_url
            self.conn = connect(url=self.url or database_url())
        if self.embedder is None:
            self.embedder = embedder(threads=2)
        label = {d["docId"]: f"{d['title']} ({d['meetingDate']})" if d["meetingDate"] else d["title"] for d in docs}
        hits = search_minutes(self.conn, self.embedder, workspace_id, [d["docId"] for d in docs], query, k)
        return [{"doc": h.doc_id, "title": label.get(h.doc_id, h.title), "text": h.content, "score": round(h.score, 3)}
                for h in hits]


class RealAI(FakeAI):
    """real_ask / real_review 로 켠 것만 진짜다. 나머지(assistant 와 꺼 둔 것)는 FakeAI 의 시험용 응답이 그대로 남는다."""

    def __init__(self, llm=None, timeout_s=None, search=None, real_ask=True, real_review=False, ask_mode="fixed", ask_search=None,
                 real_prep=False, prep_mode="all", prep_rag=None, real_secretary=False, secretary_mode="fixed"):
        assert ask_mode in ("fixed", "agent") and prep_mode in ("all", "fixed", "agent")
        self.real_secretary, self.secretary_mode = real_secretary, secretary_mode
        self.real_prep, self.prep_mode, self.prep_rag, self.prep_kind = real_prep, prep_mode, prep_rag, f"prep_{prep_mode}" if real_prep else "prep_fixed"
        self.ask_mode = ask_mode
        self._llm, self._timeout, self.search = llm, timeout_s, search or RagSearch()
        self.ask_search = ask_search or self.search
        self.real_ask, self.real_review = real_ask, real_review
        self.model = os.environ.get("RAG_LLM_MODEL") or "unset"

    def _model(self):
        if self._llm is None:
            self._llm, t = default_llm()
            self._timeout = self._timeout or t
        return self._llm, self._timeout or 40.0

    def ask(self, conn, question, meeting_id=None, workspace_id=1):
        if not self.real_ask:
            return super().ask(conn, question, meeting_id, workspace_id)
        run_id = store.start_run(conn, "answer", meeting_id, self.model)
        step, tool_calls, notes = 0, 0, []
        used = {"calls": 0, "in": 0, "out": 0}           # 검색이 쓴 LLM (회의 RAG)

        def search_info(found):
            info = dict(getattr(found, "info", None) or {})
            used["calls"] += info.get("llmCalls", 0)
            used["in"] += info.get("inputTokens", 0)
            used["out"] += info.get("outputTokens", 0)
            return info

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
            docs = store.earlier_minutes(conn, meeting_id)
            # pastDocs: 화면이 답을 기다리는 동안 이 기록을 읽어 "지난 회의록 찾기"를 할지 건너뛸지 보인다 (B5-2)
            log_tool("get_utterances", {"all": True}, {"count": len(lines), "pastDocs": len(docs)})
        agent = self.ask_mode == "agent"
        if docs and not agent:                          # 고정 방식: 질문 그대로 한 번 찾는다
            try:
                hits = self.ask_search(workspace_id, docs, question, TOP_K)
                log_tool("search_past_minutes", {"query": question, "docIds": [d["docId"] for d in docs], "k": TOP_K},
                         {"count": len(hits), "docs": [h["doc"] for h in hits], "scores": [h["score"] for h in hits],
                          **search_info(hits)})
            except Exception as e:                      # 검색이 실패해도 회의 칸은 답할 수 있다
                log.error("지난 회의록 검색 실패 run=%s error=%s", run_id, type(e).__name__)
                log_tool("search_past_minutes", {"query": question}, None, type(e).__name__)
                notes.append("지난 회의록 검색에 실패해 회의 내용만으로 답함")

        def agent_search(query, k):                     # 에이전트 방식: 모델이 고른 말로 여러 번 찾는다 (실패는 에이전트가 notes 에 남김)
            try:
                found = self.ask_search(workspace_id, docs, query, k)
            except Exception as e:
                log.error("지난 회의록 검색 실패 run=%s error=%s", run_id, type(e).__name__)
                log_tool("search_past_minutes", {"query": query, "k": k}, None, type(e).__name__)
                raise
            log_tool("search_past_minutes", {"query": query, "docIds": [d["docId"] for d in docs], "k": k},
                     {"count": len(found), "docs": [h["doc"] for h in found], "scores": [h["score"] for h in found],
                      **search_info(found)})
            return found

        counter = None
        try:
            llm, timeout = self._model()
            counter = _Counting(llm)
            if agent:
                result = answer_agent(counter, question, brief, lines, agent_search if docs else None, timeout)
            else:
                result = answer3(counter, question, brief, lines, hits, timeout)
        except Exception as e:                          # 설정 오류·모델 오류(answer3 가 다시 올린 RuntimeError 포함)
            log.error("답변 실패 run=%s error=%s", run_id, type(e).__name__)
            result = {"status": "failed", "errorCode": type(e).__name__, "meeting": None, "past": None, "general": None, "notes": []}
        if result.get("raw") is not None:               # 칸을 버린 이유를 나중에 원문으로 본다 (docs/ASK_CHANGED_DECISION.md)
            log_tool("check_answer", {"prompt": ASK_PROMPT},
                     {"kept": [k for k in ("meeting", "past", "general") if result.get(k)], "dropped": list(result.get("notes") or []),
                      "raw": result["raw"][:4000]})
        result["notes"] = notes + list(result.get("notes") or [])
        answer_id = store.add_answer(conn, question, result, meeting_id=meeting_id, run_id=run_id, workspace_id=workspace_id)
        failed = result["status"] == "failed"
        store.finish_run(conn, run_id, "failed" if failed else "done", "error" if failed else "finished",
                         llm_calls=(counter.calls if counter else 0) + used["calls"], tool_calls=tool_calls,
                         error=result.get("errorCode") if failed else None,
                         input_tokens=(counter.input_tokens if counter else 0) + used["in"] if counter or used["calls"] else None,
                         output_tokens=(counter.output_tokens if counter else 0) + used["out"] if counter or used["calls"] else None)
        return {"answerId": answer_id, "runId": run_id, "status": result["status"]}

    def prep(self, conn, run_id, series, today, workspace_id=1):
        """회의 준비 조사 (docs/PREP_AGENT.md). 실행은 store.start_prep 이 이미 시작해 두었다. 실패하면 failed 로 남긴다."""
        if not self.real_prep:
            return super().prep(conn, run_id, series, today, workspace_id)
        from ..meeting_rag.history import History
        step, counter, hist, lock = 0, None, None, threading.Lock()
        mode = "fixed" if self.prep_mode == "all" and store.series_chars(conn, series, workspace_id) > PREP_ALL_CHARS else self.prep_mode

        def log_tool(tool, inp, res=None, error=None):      # 항목 여러 개를 같이 조사하므로 순서를 잠그고 적는다
            nonlocal step
            with lock:
                step += 1
                store.log_tool_call(conn, run_id, step, tool, inp, res, error)

        def total(key):
            return (getattr(counter, {"calls": "calls", "in": "input_tokens", "out": "output_tokens"}[key]) if counter else 0) + (hist.usage[key] if hist else 0)

        try:
            hist = History(self.prep_rag, workspace_id, store.series_minutes(conn, series, workspace_id, talk=mode == "all"), store.series_done_todos(conn, series, workspace_id))
            items, left = pick(hist.items())
            log_tool("list_items", {"series": series}, {"meetings": hist.last, "items": len(items), "look": sum(i.meeting < hist.last for i in items), "left": left})
            llm, timeout = self._model()
            counter = _Counting(llm)
            res = Prep(counter, hist, mode, timeout, log=log_tool).run(items)
            log_tool("save_prep", {"prompt": PREP_PROMPT, "mode": mode},
                     {"mode": mode, "items": res, "agendas": agenda(res, today), "left": left, "meetings": hist.meetings})
            store.finish_run(conn, run_id, "done", "finished", llm_calls=total("calls"), tool_calls=step, input_tokens=total("in"), output_tokens=total("out"))
        except Exception as e:
            log.error("회의 준비 조사 실패 run=%s error=%s", run_id, type(e).__name__)
            store.finish_run(conn, run_id, "failed", "error", llm_calls=total("calls"), tool_calls=step, error=type(e).__name__,
                             input_tokens=total("in"), output_tokens=total("out"))

    def secretary(self, conn, run_id, request, today, workspace_id=1):
        """회의 비서 (docs/ASSISTANT_AGENT.md). 실행은 store.start_secretary 가 이미 시작해 두었다. 제안만 남기고 아무것도 저장하지 않는다.
        지난 일 조사(open_items)가 쓴 모델 비용은 그 조사의 실행 기록에 남는다."""
        if not self.real_secretary:
            return super().secretary(conn, run_id, request, today, workspace_id)
        from .secretary import DbRecords, save
        step, counter = 1, None                          # 1 은 request

        def log_tool(tool, inp, res=None, error=None):
            nonlocal step
            step += 1
            store.log_tool_call(conn, run_id, step, tool, inp, res, error)

        def used():
            return {"llm_calls": counter.calls if counter else 0, "tool_calls": step, "input_tokens": counter.input_tokens if counter else None,
                    "output_tokens": counter.output_tokens if counter else None}

        try:
            desk = Desk(DbRecords(conn, self, today, workspace_id), request, today)
            llm, timeout = self._model()
            counter = _Counting(llm)
            res = Secretary(counter, desk, self.secretary_mode, timeout, log=log_tool).run(request)
            step += 1
            save(conn, run_id, step, desk, res["final"], {"prompt": SECRETARY_PROMPT, "mode": self.secretary_mode})
            store.finish_run(conn, run_id, "done", res["stop"], **used())
        except Exception as e:
            log.error("회의 비서 실패 run=%s error=%s", run_id, type(e).__name__)
            store.finish_run(conn, run_id, "failed", "error", error=type(e).__name__, **used())

    def gap_todos(self, conn, meeting_id):
        """팀 보드에 없는 할 일 찾기 (회의 끝 한 번, wherewe/docs/GAP_TODOS.md). 마지막 안건 보드와 전체 발언을 읽고 모델을 한 번 부른다.
        보드가 없으면 빈 보드로 본다(팀 서버가 아무 보드도 못 보냈어도 회의 끝 할 일은 찾는다). 실패하면 failed 로 남기고 화면은 보드 할 일만 쓴다."""
        run_id = store.start_run(conn, "gap_todos", meeting_id, self.model)
        step, counter = 0, None

        def log_tool(tool, inp, res=None, error=None):
            nonlocal step
            step += 1
            store.log_tool_call(conn, run_id, step, tool, inp, res, error)

        try:
            b = store.get_board(conn, meeting_id, "agenda_board")
            log_tool("get_board", {}, {"found": bool(b), "version": b["version"] if b else None,
                                       "basedOnSeq": (b["payload"] or {}).get("basedOnSeq") if b else None})
            lines = [{"seq": u["seq"], "speaker": u["speaker"], "text": u["text"]} for u in store.utterances(conn, meeting_id, limit=100000)]
            log_tool("get_utterances", {"all": True}, {"count": len(lines)})
            llm, timeout = self._model()
            counter = _Counting(llm)
            res = find_gap_todos(counter, lines, b["payload"] if b else {}, timeout_s=timeout)
            log_tool("save_gap_todos", {"proposed": res["proposed"], "prompt": GAP_PROMPT},
                     {"todos": res["todos"], "dropped": res["dropped"], "raw": (res["raw"] or "")[:4000]})
            store.finish_run(conn, run_id, "done", "finished", llm_calls=counter.calls, tool_calls=step,
                             input_tokens=counter.input_tokens, output_tokens=counter.output_tokens)
            return {"runId": run_id, "count": len(res["todos"]), "status": "done"}
        except Exception as e:
            log.error("보드 밖 할 일 찾기 실패 run=%s error=%s", run_id, type(e).__name__)
            store.finish_run(conn, run_id, "failed", "error", llm_calls=counter.calls if counter else 0, tool_calls=step,
                             error=type(e).__name__, input_tokens=counter.input_tokens if counter else None,
                             output_tokens=counter.output_tokens if counter else None)
            return {"runId": run_id, "count": 0, "status": "failed", "errorCode": type(e).__name__}

    def review(self, conn, meeting_id):
        """② 진짜. 회의가 끝난 뒤 최신 안건 보드와 전체 발언으로 확인 목록을 만든다 (agents/agent2.py 를 그대로 쓴다).
        ① 이 이 회의를 끝까지 마쳤으면 ① 의 알림과 끝까지 보류한 후보만 넘겨받는다 (① 이 '안 함'으로 거른 것은 다시 올리지 않는다).
        ① 이 돌지 않았거나 중간에 멈췄거나 모델 오류가 있었으면 넘기지 않는다 (→ 빈 담당·기한을 전부 올리는 쪽으로 돈다).
        지난 회의의 할 일(carry_over)은 같은 모임의 바로 앞 회의에서 가져온다. 확정 회의록이 있으면 회의록, 없으면 마지막 안건 보드. 회의 준비에서 [끝남]으로 고른 할 일은 뺀다 (store.carry_todos).
        실패하면 이전 확인 목록은 그대로 두고 실행 기록만 failed 로 남긴다."""
        if not self.real_review:
            return super().review(conn, meeting_id)
        meeting = store.get_meeting(conn, meeting_id)
        run_id = store.start_run(conn, "review", meeting_id, self.model)
        step, counter, search_log = 0, None, {"calls": 0, "errors": 0, "hits": []}

        def log_tool(tool, inp, res=None, error=None):
            nonlocal step
            step += 1
            store.log_tool_call(conn, run_id, step, tool, inp, res, error)

        try:
            b = store.get_board(conn, meeting_id, "agenda_board")
            log_tool("get_board", {}, {"found": bool(b), "version": b["version"] if b else None})
            if not b:
                raise LookupError("안건 보드가 아직 없음")
            lines = [{"seq": u["seq"], "text": u["text"]} for u in store.utterances(conn, meeting_id, limit=100000)]
            log_tool("get_utterances", {"all": True}, {"count": len(lines)})
            rec = store.assistant_record(conn, meeting_id)
            a1 = rec["a1"]
            log_tool("get_assistant_record", {}, {"used": a1 is not None, "why": rec["why"],
                                                  "alerts": len(a1["alerts"]) if a1 else 0, "held": len(a1["held"]) if a1 else 0,
                                                  "notHelpfulDropped": rec.get("notHelpfulDropped", 0), "quiet": rec.get("quiet", 0)})
            prev = store.carry_todos(conn, meeting_id)
            log_tool("get_previous_todos", {}, {"meetingId": prev["meetingId"] if prev else None,
                                                "source": prev["source"] if prev else None,
                                                "count": len(prev["todos"]) if prev else 0,
                                                "skipped": prev["skipped"] if prev else 0})
            docs = store.earlier_minutes(conn, meeting_id)
            ws = meeting["workspace_id"] if meeting else 1

            def search_fn(query, k):
                search_log["calls"] += 1
                try:
                    hits = self.search(ws, docs, query, k)
                except Exception as e:                  # 검색이 안 돼도 나머지 확인은 계속한다 (충돌 확인만 빈다)
                    search_log["errors"] += 1
                    log.error("② 지난 회의록 검색 실패 run=%s error=%s", run_id, type(e).__name__)
                    return []
                search_log["hits"].append(len(hits))
                return hits

            tb = Toolbox(b["payload"], lines, search_fn=search_fn if docs else None)
            verify_log = {"calls": 0, "supported": 0, "weak": []}       # 근거 확인은 ② 안에서 바로 불려서 여기서 센다 (기록용, 판단은 그대로)
            _verify = tb.verify_citation

            def counted_verify(claim, evidence_seqs, _f=_verify):
                r = _f(claim=claim, evidence_seqs=evidence_seqs)
                verify_log["calls"] += 1
                if r.get("ok") and r.get("supported"):
                    verify_log["supported"] += 1
                elif r.get("ok"):
                    verify_log["weak"].append({"evidenceSeqs": list(evidence_seqs or []), "missingCount": len(r.get("missing") or [])})   # 글은 남기지 않는다
                return r
            tb.verify_citation = counted_verify
            llm, timeout = self._model()
            counter = _Counting(llm)
            res = agent2_review(tb, counter, a1=a1, prev_minutes=None, timeout_s=timeout,
                                past_todos=prev["todos"] if prev else [])
            if verify_log["calls"]:
                log_tool("verify_citation", {"sentences": verify_log["calls"]},
                         {"supported": verify_log["supported"], "weak": verify_log["weak"]})
            if search_log["calls"]:
                log_tool("search_past_minutes", {"calls": search_log["calls"]},
                         {"hitCounts": search_log["hits"], "errors": search_log["errors"]},
                         "검색 일부 실패" if search_log["errors"] else None)
            if not res["saved"].get("ok", True):          # 저장 검증에서 막히면 빈 목록으로 덮어쓰지 않고 실패로 남긴다
                raise ValueError("save_review_list 거절: " + str(res["saved"].get("error")))
            items = res["items"]
            store.replace_review(conn, meeting_id, run_id, items)
            kinds = {}
            for it in items:
                kinds[it["kind"]] = kinds.get(it["kind"], 0) + 1
            log_tool("save_review_list", {"items": len(items)}, {"count": len(items), "kinds": kinds})
            store.finish_run(conn, run_id, "done", "finished", llm_calls=counter.calls, tool_calls=step,
                             input_tokens=counter.input_tokens, output_tokens=counter.output_tokens)
            return {"runId": run_id, "count": len(items), "status": "done", "modelErrors": res["modelErrors"]}
        except Exception as e:
            log.error("② 실패 run=%s error=%s", run_id, type(e).__name__)
            store.finish_run(conn, run_id, "failed", "error", llm_calls=counter.calls if counter else 0, tool_calls=step,
                             error=type(e).__name__, input_tokens=counter.input_tokens if counter else None,
                             output_tokens=counter.output_tokens if counter else None)
            return {"runId": run_id, "count": 0, "status": "failed", "errorCode": type(e).__name__}
