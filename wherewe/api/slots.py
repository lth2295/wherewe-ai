"""AI 자리. 서버는 이 인터페이스만 부르고, 지금 들어 있는 것은 시험용 가짜(FakeAI)다.

진짜 ①(wherewe/agents/agent1.py)·②(agent2.py)·세 칸 답변(answer3.py)을 붙일 때는 같은 이름의 메서드를 가진
클래스를 만들어 make_router(ai=...) 로 바꿔 끼운다. 가짜도 실행 기록·도구 호출·알림·확인 목록을 진짜와 같은 표에
같은 모양으로 쓰므로, 표 모양과 API 가 실제 흐름에서 맞는지는 지금 확인된다.

가짜 규칙: 문구에 [시험용] 을 붙이고, 근거 줄은 실제 있는 줄 번호만 쓰며, 확정·공유 표현은 쓰지 않는다.
"""
import datetime
import time

from . import store

GENERAL_MARK = "회의 내용이 아니라 일반 설명이에요"     # wherewe/agents/answer3.py 와 같은 문구


class NoUtterances(Exception):
    """줄이 하나도 없는 회의에는 근거를 댈 수 없어 가짜 알림도 못 만든다."""


class FakeAI:
    model = "fake"

    def assistant(self, conn, meeting_id, mode="fixed"):
        """① 가짜. 마지막 줄을 근거로 알림 하나와 보류 하나, 판단 기록 셋(알림·보류·안 함)을 남긴다."""
        lines = store.utterances(conn, meeting_id, limit=100000)
        if not lines:
            raise NoUtterances()
        last = lines[-1]["seq"]
        run_id = store.start_run(conn, "assistant_agent" if mode == "agent" else "assistant_fixed", meeting_id, self.model)
        alert = {"kind": "weak_evidence", "text": "[시험용] 이 줄은 근거가 약해 보여요", "evidenceSeqs": [last],
                 "reason": "시험용 가짜 알림이에요. 실제 판단이 아니에요", "itemId": "fake-1", "atSeq": last}
        recheck = {"itemId": "fake-2", "afterSeq": last, "reason": "시험용 가짜 보류예요", "createdAtSeq": last}
        steps = [("get_board", {}, {"ok": True}), ("get_utterances", {"seqs": [last]}, {"ok": True, "lines": [last]}),
                 ("emit_alert", {"kind": alert["kind"], "evidence_seqs": [last]}, {"ok": True}),
                 ("schedule_recheck", {"item_id": "fake-2", "after_seq": last}, {"ok": True})]
        for i, (tool, inp, res) in enumerate(steps, 1):
            store.log_tool_call(conn, run_id, i, tool, inp, res)
        alert_id = store.add_alert(conn, meeting_id, run_id, alert)
        store.add_recheck(conn, meeting_id, run_id, recheck)
        for d in ({"key": "fake-1", "decision": "알림", "reason": "시험용 가짜 판단이에요 (알림)"},
                  {"key": "fake-2", "decision": "보류", "reason": "시험용 가짜 판단이에요 (보류)"},
                  {"key": "fake-3", "decision": "안 함", "reason": "시험용 가짜 판단이에요 (안 함)"}):
            store.add_decision(conn, meeting_id, run_id, {**d, "atSeq": last, "itemText": "[시험용] 후보", "toolCalls": 1})
        store.finish_run(conn, run_id, "done", "fake", llm_calls=0, tool_calls=len(steps))
        return {"runId": run_id, "alertIds": [alert_id]}

    def review(self, conn, meeting_id):
        """② 가짜. 마지막 줄을 가리키는 확인 항목 하나. 초안 문장은 쓰지 않는다."""
        lines = store.utterances(conn, meeting_id, limit=100000)
        run_id = store.start_run(conn, "review", meeting_id, self.model)
        items = [{"kind": "weak_evidence", "target": "[시험용] 확인 항목", "why": "시험용 가짜 항목이에요",
                  "evidenceSeqs": [lines[-1]["seq"]] if lines else []}]
        store.log_tool_call(conn, run_id, 1, "get_board", {}, {"ok": True})
        store.log_tool_call(conn, run_id, 2, "save_review_list", {"items": len(items)}, {"ok": True, "count": len(items)})
        store.replace_review(conn, meeting_id, run_id, items)
        store.finish_run(conn, run_id, "done", "fake", llm_calls=0, tool_calls=2)
        return {"runId": run_id, "count": len(items)}

    prep_kind = "prep_fixed"

    def prep(self, conn, run_id, series, today, workspace_id=1):
        """회의 준비 조사 가짜. 바로 앞 회의의 할 일을 모두 '확인 필요'로 돌려준다. 근거는 없다."""
        prev = store.latest_series_todos(conn, series, workspace_id) or {"meetingId": None, "title": None, "todos": []}
        items = [{"key": f"fake-{i}", "kind": "todo", "text": t, "meeting": 1, "owner": None, "due": None, "status": "확인 필요", "evidence": [],
                  "reason": "[시험용] 가짜 응답이에요. 실제로 조사하지 않았어요", "agenda": "", "calls": 0, "steps": []}
                 for i, t in enumerate(dict.fromkeys(prev["todos"]), 1)]
        store.log_tool_call(conn, run_id, 1, "list_items", {"series": series}, {"items": len(items), "look": len(items), "left": 0})
        store.log_tool_call(conn, run_id, 2, "save_prep", {}, {
            "items": items, "agendas": [{"key": r["key"], "title": f"{r['text']} 어떻게 됐는지"[:60], "tags": []} for r in items], "left": 0,
            "meetings": [{"n": i, "id": m["id"], "title": m["title"], "date": str(m["meetingDate"] or ""), "docId": m["docId"]}
                         for i, m in enumerate(store.series_minutes(conn, series, workspace_id), 1)]})
        store.finish_run(conn, run_id, "done", "fake", llm_calls=0, tool_calls=2)

    def secretary(self, conn, run_id, request, today, workspace_id=1):
        """회의 비서 가짜. 부탁과 상관없이, 초안 회의록의 담당 없는 할 일을 모아 일주일 뒤 회의 하나를 제안한다. 없으면 제안하지 않는다."""
        from .secretary import DbRecords, save
        from ..agents.desk import DRAFT, Desk
        desk = Desk(DbRecords(conn, self, today, workspace_id), request, today)
        todos = [f"{x['series']} {t['text']}".strip() for x in desk.m.values() if x["status"] == DRAFT for t in x["todos"] if not t["owner"]]
        store.log_tool_call(conn, run_id, 2, "list_meetings", {}, {"rows": desk.list_meetings()})
        if todos:
            desk.call("create_meeting", {"title": "[시험용] 담당 정하기", "date": (today + datetime.timedelta(days=7)).isoformat(), "agendas": todos[:20]})
        save(conn, run_id, 3, desk, "[시험용] 가짜 응답이에요. 부탁을 읽지 않았어요")
        store.finish_run(conn, run_id, "done", "fake", llm_calls=0, tool_calls=3)

    def ask(self, conn, question, meeting_id=None, workspace_id=1):
        """세 칸 답변 가짜. 회의에 줄이 있으면 회의 칸과 일반 설명 칸을, 없으면 '나오지 않았어요'를 남긴다.
        화면의 세 상태(B5-2 만드는 중, B5-3 실패, B5-4 없음)를 띄워 보려고 질문 속 표시를 받는다:
        [시험:느림] 단계마다 1.5초 쉬며 진짜와 같은 순서로 기록, [시험:실패] 답을 만들지 못함, [시험:없음] 어디에도 없음."""
        slow, fail, none = "[시험:느림]" in question, "[시험:실패]" in question, "[시험:없음]" in question
        lines = store.utterances(conn, meeting_id, limit=100000) if meeting_id else []
        docs = store.earlier_minutes(conn, meeting_id) if meeting_id else []
        run_id = store.start_run(conn, "answer", meeting_id, self.model)
        step = 0

        def log_tool(tool, inp, res, error=None):
            nonlocal step
            step += 1
            store.log_tool_call(conn, run_id, step, tool, inp, res, error)
            if slow:
                time.sleep(1.5)

        log_tool("get_board", {}, {"ok": True})
        if meeting_id is not None:
            log_tool("get_utterances", {"all": True}, {"count": len(lines), "pastDocs": len(docs)})
            if docs:
                log_tool("search_past_minutes", {"query": question}, {"count": 0})
        if fail:
            result = {"status": "failed", "errorCode": "FakeFailure", "meeting": None, "past": None, "general": None, "notes": []}
        elif lines and not none:
            result = {"status": "answered",
                      "meeting": {"text": "[시험용 답변] 이 칸은 가짜 응답이에요", "cites": [lines[-1]["seq"]]},
                      "past": None,
                      "general": {"text": "[시험용] 일반 설명 칸도 가짜 응답이에요", "mark": GENERAL_MARK},
                      "notes": []}
        else:
            result = {"status": "not_found", "meeting": None, "past": None, "general": None, "notes": []}
        answer_id = store.add_answer(conn, question, result, meeting_id=meeting_id, run_id=run_id, workspace_id=workspace_id)
        failed = result["status"] == "failed"
        store.finish_run(conn, run_id, "failed" if failed else "done", "error" if failed else "fake", llm_calls=0, tool_calls=step,
                         error="FakeFailure" if failed else None)
        return {"answerId": answer_id, "runId": run_id, "status": result["status"]}
