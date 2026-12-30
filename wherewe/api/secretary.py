"""회의 비서의 서버 쪽: DB 에서 기록 읽기(DbRecords)와, 사람이 승인한 제안을 저장하기(apply). docs/ASSISTANT_AGENT.md 5절."""
import time
import uuid

from . import store
from ..agents.desk import CONFIRMED, DRAFT, PLANNED, from_doc

WAIT_S = 180                 # 다른 화면이 같은 모임을 조사하는 중이면 끝나길 기다리는 시간


class DbRecords:
    """agents/desk.py 의 records. ai 는 지난 일 조사(prep)를 하는 slots.FakeAI 또는 real_ai.RealAI"""

    def __init__(self, conn, ai, today, workspace_id=1):
        self.conn, self.ai, self.today, self.ws, self._talk = conn, ai, today, workspace_id, {}
        self.meetings = [{"id": m["id"], "title": m["title"], "series": m["series"], "date": m["date"].isoformat(), "status": self._status(m),
                          "agendas": [a["title"] for a in m["agendas"] or []], **from_doc(m["doc"])} for m in store.desk_meetings(conn, workspace_id)]

    @staticmethod
    def _status(m):
        if m["minutes_status"]:
            return CONFIRMED if m["minutes_status"] == "confirmed" else DRAFT
        return PLANNED if m["planned"] else "기록 없음" if m["status"] == "ended" else "진행 중"

    def talk(self, meeting_id):
        if meeting_id not in self._talk:
            self._talk[meeting_id] = store.utterances(self.conn, int(meeting_id), limit=100000)
        return self._talk[meeting_id]

    def open_items(self, series):
        """지금 기록으로 조사한 결과가 있으면 그대로 쓰고, 없으면 조사한다 (회의 준비 화면에도 같은 결과가 보인다)."""
        got, until = store.latest_prep(self.conn, series, self.ws), time.monotonic() + WAIT_S
        if got["status"] != "running" and (got["status"] != "done" or got["stale"]):
            run_id, fresh = store.start_prep(self.conn, self.ai.prep_kind, series, self.ai.model)
            if fresh:
                self.ai.prep(self.conn, run_id, series, self.today, self.ws)
            got = store.latest_prep(self.conn, series, self.ws)
        while got["status"] == "running" and time.monotonic() < until:
            time.sleep(1)
            got = store.latest_prep(self.conn, series, self.ws)
        if got["status"] != "done":
            raise LookupError("지난 일 조사 실패")
        return got


def save(conn, run_id, step, desk, final, info=None):
    """제안을 실행 기록에 남긴다. meetings: 제안에 나온 회의 번호 → 화면에 보일 이름"""
    used = {c["meeting"] for c in desk.changes}
    store.log_tool_call(conn, run_id, step, "save_proposal", info or {}, {
        "final": final, "changes": desk.changes, "meetings": {i: {k: desk.m[i][k] for k in ("title", "series", "date")} for i in used}})


def apply(conn, run_id, accept):
    """고른 제안을 저장한다. 저장하기 직전에 지금 값을 다시 본다. {변경 id: {"result", ...}} (이미 저장한 것도 함께) 또는 None(없는 실행).
    result: saved | changed(그사이 값이 바뀜) | confirmed(그사이 확정됨) | exists(같은 날 회의가 생김) | started(회의가 시작됨) | gone(줄이 없어짐)"""
    with conn.transaction():
        run = store.secretary_run(conn, run_id, lock=True)       # 두 번 눌러도 한 번만 저장한다
        if run is None or run["status"] != "done":
            return None
        done, out, edits = {k for k, v in run["applied"].items() if v["result"] == "saved"}, {}, {}
        for c in run["changes"]:
            if c["id"] not in accept or c["id"] in done:
                continue
            if c["do"] == "create_meeting":
                out[c["id"]] = _create(conn, run_id, c)
            elif c["do"] == "add_agenda":
                a = {"id": f"s-{run_id}-{c['id']}", "title": c["title"]}
                ok = store.add_plan_agenda(conn, int(c["meeting"]), a)
                out[c["id"]] = {"result": "saved" if ok else "started", "meetingId": int(c["meeting"])}
            else:
                edits.setdefault(int(c["meeting"]), []).append(c)
        for mid, changes in edits.items():
            out.update(_edit(conn, mid, changes))
        if out:
            store.log_tool_call(conn, run_id, store.last_step(conn, run_id) + 1, "apply", {"accept": sorted(out)}, out)
        return {**run["applied"], **out}


def _create(conn, run_id, c):
    if c["series"] and store.same_day_meeting(conn, c["series"], c["date"]):
        return {"result": "exists"}
    m = store.create_meeting(conn, c["title"], c["series"], c["date"], planned=True,
                             agendas=[{"id": f"s-{run_id}-{c['id']}-{i}", "title": t} for i, t in enumerate(c["agendas"], 1)])
    return {"result": "saved", "meetingId": m["id"]}


def _edit(conn, mid, changes):
    """한 회의록의 할 일 고치기·더하기를 한 번에 저장한다 (version 은 한 번만 오른다)."""
    mn = store.get_minutes(conn, mid)
    if mn is None or mn["status"] == "confirmed":
        return {c["id"]: {"result": "confirmed" if mn else "gone", "meetingId": mid} for c in changes}
    doc, out = mn["doc"], {}
    rows = {it.get("id"): it for sec in doc for it in sec["items"]}
    for c in changes:
        if c["do"] == "add_todo":
            sec = next((s for s in doc if "할 일" in s["title"]), None)
            if sec is None:
                sec = {"title": "할 일", "items": []}
                doc.append(sec)
            sec["items"].append({"id": uuid.uuid4().hex[:12], "text": c["text"], "cites": [], "manual": True, "isTodo": True, "owner": c["owner"], "due": c["due"]})
            out[c["id"]] = {"result": "saved", "meetingId": mid}
            continue
        it = rows.get(c["itemId"])
        now = it and {k: (it.get(k) or "").strip() or None for k in ("owner", "due")}
        if it is None or (it.get("text") or "").strip() != c["text"]:
            out[c["id"]] = {"result": "gone" if it is None else "changed", "meetingId": mid}
        elif now != c["before"]:
            out[c["id"]] = {"result": "changed", "meetingId": mid, "now": now}
        else:
            it.update({k: c[k] for k in ("owner", "due") if k in c})
            out[c["id"]] = {"result": "saved", "meetingId": mid}
    if any(r["result"] == "saved" for r in out.values()):
        result, _ = store.save_minutes(conn, mid, doc, "draft", mn["templateName"], mn["version"])
        if result != "saved":                            # 읽고 나서 저장하기까지 사이에 다른 쪽이 저장함
            out = {c["id"]: {"result": "changed" if result == "conflict" else result, "meetingId": mid} for c in changes}
    return out
