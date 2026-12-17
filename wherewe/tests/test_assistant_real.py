"""① 자동 동작 시험. 실제 Postgres 필요. 모델·검색은 가짜를 끼운다 (돈·모델 다운로드 없음).
실행: python wherewe/tests/test_assistant_real.py   (WHEREWE_TEST_DATABASE_URL, DB 이름은 test 로 끝나야 함)
"""
import json, pathlib, sys, threading
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from wherewe.db.db import database_url, connect


def _guard():
    def stop(msg, code):
        if __name__ == "__main__":
            print(msg); sys.exit(code)
        import pytest
        if code == 0:
            pytest.skip(msg, allow_module_level=True)
        raise RuntimeError(msg)
    url = database_url(test=True)
    if not url:
        stop("건너뜀: WHEREWE_TEST_DATABASE_URL (또는 RAG_TEST_DATABASE_URL) 이 없음", 0)
    from psycopg.conninfo import conninfo_to_dict
    name = conninfo_to_dict(url).get("dbname", "")
    if not name.endswith("test"):
        stop(f"중단: 시험 DB 이름은 test 로 끝나야 함 (지금 {name!r})", 2)
    return url


URL = _guard()

from fastapi import FastAPI
from fastapi.testclient import TestClient

import server.service                       # noqa: F401  (팀 summary/ 경로를 넣어 준다. on_end 가 input_adapter 를 쓴다)
from wherewe.db.migrate import migrate
from wherewe.db.db import make_pool
from wherewe.api import store
from wherewe.api.routes import make_router
from wherewe.api.live_assistant import LiveAssistant
from wherewe.api.on_end import _after_end
from wherewe.agents.run_agent1 import HeuristicLLM
from wherewe.team_api import Reply

with connect(URL) as c:
    migrate(c)
    c.execute("TRUNCATE wherewe_meetings, wherewe_agent_runs, wherewe_answers RESTART IDENTITY CASCADE")

POOLS = []


def _fail_hook(t, v, tb):
    import traceback
    traceback.print_exception(t, v, tb)
    for p in POOLS:
        p.close()


sys.excepthook = _fail_hook


class Scripted:
    """정해 둔 답을 차례로 돌려주는 모델. 다 쓰면 '안 함'."""
    model = "scripted"

    def __init__(self, *replies):
        self.replies = list(replies)

    def generate(self, system, user, timeout_s):
        r = self.replies.pop(0) if self.replies else {"decision": "안 함", "reason": "끝"}
        if isinstance(r, Exception):
            raise r
        return Reply(json.dumps(r, ensure_ascii=False), input_tokens=100, output_tokens=20)


class Seen(HeuristicLLM):
    model = "heuristic"


def make(llm, search=None, mode="fixed", scan=False, wait=None):
    """wait 를 주면 발언 알림(on_utterances)을 잇고 그만큼 기다린 줄도 읽는다 (12-15). 주지 않으면 보드만 기다린다."""
    pool = make_pool(URL, max_size=4)
    POOLS.append(pool)
    live = LiveAssistant(pool, lambda: (llm, 5.0), search=search, mode=mode, scan=scan,
                         **({"scan_wait_s": wait} if wait is not None else {}))
    notified = []

    def on_board(mid):
        notified.append(mid)
        live.notify(mid)
    app = FastAPI()
    app.include_router(make_router(pool, on_board=on_board, on_utterances=live.heard if wait is not None else None))
    return TestClient(app), pool, live, notified


LINES = ["장소는 시청 앞 광장으로 해요", "정원은 30명으로 가요", "포스터는 누가 만들지 정해야 해요", "예산 얘기는 다음에 해요",
         "포스터 시안은 이번 주 안에 봐요"]


def board(version, seq, todos):
    return {"version": version, "basedOnSeq": seq, "agendas": [{
        "agendaId": 1, "status": "DISCUSSING", "decisionPoints": [], "todos": todos}]}


T1 = {"id": "t1", "task": "포스터 제작", "assigneeName": "", "dueText": "", "evidenceSeqs": [3]}
T2 = {"id": "t2", "task": "예산안 정리", "assigneeName": "", "dueText": "", "evidenceSeqs": [4]}


def meeting(cl, title, lines=LINES, series=None):
    mid = cl.post("/wherewe/meetings", json={"title": title, **({"series": series} if series else {})}).json()["id"]
    if lines:
        cl.post(f"/wherewe/meetings/{mid}/utterances", json={"lines": [{"seq": i + 1, "text": t} for i, t in enumerate(lines)]})
    return mid


def put(cl, mid, b):
    r = cl.put(f"/internal/meetings/{mid}/agenda-board", json=b)
    assert r.status_code == 200, r.text
    return r.json()["result"]


def alerts(cl, mid):
    return cl.get(f"/wherewe/meetings/{mid}/alerts").json()


def runs(pool, mid, kind=None):
    with pool.connection() as conn:
        rows = store._all(conn, "SELECT id, kind, status, llm_calls, tool_calls, input_tokens, output_tokens, error FROM wherewe_agent_runs "
                          "WHERE meeting_id = %s ORDER BY id", (mid,))
    return [r for r in rows if kind is None or r["kind"] == kind]


# ---- 1) 보드가 저장되면 자동으로 돌아 알림·기록이 남는다 ----
cl, pool, live, notified = make(Seen())
m1 = meeting(cl, "회의1")
assert put(cl, m1, board(1, 4, [T1])) == "stored"
assert live.wait_idle(20)
a = alerts(cl, m1)["alerts"]
assert notified == [m1]
assert len(a) == 1 and a[0]["kind"] == "missing_owner_or_due" and a[0]["itemId"] == "todo@3", a
assert a[0]["evidenceSeqs"] == [3] and a[0]["atSeq"] == 4
r1 = runs(pool, m1)
assert len(r1) == 1 and r1[0]["kind"] == "assistant_fixed" and r1[0]["status"] == "done"
assert r1[0]["llm_calls"] >= 1 and r1[0]["input_tokens"] is not None
with pool.connection() as conn:
    tools = [t["tool"] for t in store._all(conn, "SELECT tool FROM wherewe_tool_calls WHERE run_id = %s ORDER BY step", (r1[0]["id"],))]
assert "get_utterances" in tools and "emit_alert" in tools, tools
d1 = cl.get(f"/wherewe/meetings/{m1}/assistant-decisions").json()["decisions"]
assert len(d1) == 1 and d1[0]["decision"] == "알림" and d1[0]["itemKey"] == "todo@3" and d1[0]["itemType"] == "todo", d1
assert d1[0]["itemText"] == "포스터 제작" and d1[0]["runId"] == r1[0]["id"] and d1[0]["atSeq"] == 4 and d1[0]["reason"], d1
assert d1[0]["raw"] and d1[0]["raw"].lstrip().startswith("{"), "판단의 마지막 모델 답 원문을 남긴다 (0011)"

# ---- 2) 같은 보드를 다시 받거나 같은 항목이 다시 보여도 중복 알림·중복 실행이 없다 ----
assert put(cl, m1, board(1, 4, [T1])) == "stored"           # 같은 version 은 다시 저장된다 → 깨우지만 이미 처리한 보드
assert live.wait_idle(20)
assert len(alerts(cl, m1)["alerts"]) == 1 and len(runs(pool, m1)) == 1
assert put(cl, m1, board(2, 5, [T1])) == "stored"           # 새 보드, 이미 알린 항목
assert live.wait_idle(20)
assert len(alerts(cl, m1)["alerts"]) == 1 and len(runs(pool, m1)) == 1, "이미 알린 항목은 다시 판단하지 않는다"

# ---- 3) 낡은 보드(stale)는 깨우지 않는다 ----
n = len(notified)
assert put(cl, m1, board(1, 4, [T1])) == "stale"
assert len(notified) == n

# ---- 4) 새 항목이 생기면 그것만 판단한다 ----
assert put(cl, m1, board(3, 5, [T1, T2])) == "stored"
assert live.wait_idle(20)
a = alerts(cl, m1)["alerts"]
assert len(a) == 2 and a[1]["evidenceSeqs"] == [4], a
assert len(runs(pool, m1)) == 2

# ---- 5) 보류 → 때가 되면 다시 판단해 알림, 보류는 DB 에 남는다 ----
llm = Scripted({"decision": "보류", "reason": "다음 줄을 더 봐요", "recheck_after_seq": 5},
               {"decision": "알림", "kind": "missing_owner_or_due", "text": "담당과 기한이 아직 안 나왔어요",
                "evidence_seqs": [3], "reason": "여전히 비어 있음"})
cl5, pool5, live5, _ = make(llm)
m5 = meeting(cl5, "보류")
put(cl5, m5, board(1, 4, [T1]))
assert live5.wait_idle(20)
assert alerts(cl5, m5)["alerts"] == []
rc = alerts(cl5, m5)["rechecks"]
assert len(rc) == 1 and rc[0]["afterSeq"] == 5, rc
put(cl5, m5, board(2, 5, [T1]))
assert live5.wait_idle(20)
a5 = alerts(cl5, m5)["alerts"]
assert len(a5) == 1 and a5[0]["evidenceSeqs"] == [3]
assert len(runs(pool5, m5)) == 2 and not llm.replies
d5 = cl5.get(f"/wherewe/meetings/{m5}/assistant-decisions").json()["decisions"]
assert [d["decision"] for d in d5] == ["보류", "알림"] and d5[0]["reason"] == "다음 줄을 더 봐요", d5

# ---- 6) 회의가 끝나면 finish 가 보류를 마무리한다 (보류로 끝낼 수 없다) ----
llm = Scripted({"decision": "보류", "reason": "더 봐요", "recheck_after_seq": 99},
               {"decision": "알림", "kind": "missing_owner_or_due", "text": "담당과 기한이 아직 안 나왔어요",
                "evidence_seqs": [3], "reason": "끝까지 비어 있음"})
cl6, pool6, live6, _ = make(llm)
m6 = meeting(cl6, "마무리")
put(cl6, m6, board(1, 4, [T1]))
assert live6.wait_idle(20)
assert alerts(cl6, m6)["alerts"] == []
out = live6.finish(m6)
assert out and out["alerts"] == 1 and out["error"] is None, out
assert len(alerts(cl6, m6)["alerts"]) == 1
assert live6.finish(m6) is None, "마무리는 한 번만 (세션이 정리됨)"
with pool6.connection() as conn:                             # ② 가 읽는 마무리 표시
    rec = store.assistant_record(conn, m6)
assert rec["why"] == "used" and rec["a1"]["held"] == [] and rec["a1"]["alerts"][0]["evidenceSeqs"] == [3], rec

# ---- 6-1) 판단할 게 없어도 마무리 표시는 남는다 (② 가 "① 이 다 걸렀다"고 믿을 수 있게) ----
cl61, pool61, live61, _ = make(Seen())
m61 = meeting(cl61, "빈 마무리")
put(cl61, m61, board(1, 4, []))
assert live61.wait_idle(20) and runs(pool61, m61) == []
out61 = live61.finish(m61)
assert out61 and out61["alerts"] == 0 and out61["error"] is None, out61
with pool61.connection() as conn:
    assert store.assistant_record(conn, m61) == {"a1": {"alerts": [], "held": []}, "why": "used", "notHelpfulDropped": 0, "quiet": 0}

# ---- 6-2) [도움 안 됨] 반영 (docs/ALERT_FEEDBACK.md): 진행자가 누른 알림은 ② 에 안 넘기고,
#      같은 종류 2개를 누른 뒤에 생긴 같은 종류 알림만 회의 중 카드로 안 띄운다(quiet). 시각은 직접 박아 순서를 정한다 ----
with pool6.connection() as conn:
    r62 = store.start_run(conn, "assistant_fixed", m6, "scripted")
    store.finish_run(conn, r62, "done", "finished")
    a0 = alerts(cl6, m6)["alerts"][0]["id"]                  # 6) 에서 생긴 담당·기한 알림
    mk = lambda kind, seq: store.add_alert(conn, m6, r62, {"kind": kind, "text": f"{kind} {seq}", "evidenceSeqs": [seq],
                                                          "reason": "시험", "itemId": f"scan@{seq}", "atSeq": seq})
    a1, a2, a5, a4, a3 = mk("missing_owner_or_due", 1), mk("missing_owner_or_due", 2), mk("missing_owner_or_due", 5), \
        mk("missing_owner_or_due", 4), mk("conflict", 3)
    at = lambda sec: f"2026-12-17 10:00:{sec:02d}+09"
    for aid, sec in ((a0, 0), (a1, 1), (a2, 2), (a5, 35), (a4, 50), (a3, 55)):
        conn.execute("UPDATE wherewe_alerts SET created_at = %s WHERE id = %s", (at(sec), aid))
    for aid, role, who, sec in ((a0, "host", "h", 30), (a2, "guest", "g", 31), (a1, "host", "h", 40), (a1, "guest", "g", 41)):
        assert store.add_alert_feedback(conn, m6, aid, role, who) >= 1
        conn.execute("UPDATE wherewe_alert_feedback SET created_at = %s WHERE alert_id = %s AND viewer = %s", (at(sec), aid, who))
    got = {a["id"]: a for a in store.list_alerts(conn, m6)}
    assert [aid for aid, a in got.items() if a["quiet"]] == [a4], "진행자가 같은 종류 둘을 누른 뒤(40초) 생긴 같은 종류만 조용히"
    assert not got[a5]["quiet"], "하나만 누른 뒤(35초)에 생긴 알림은 그대로 띄운다"
    assert not got[a3]["quiet"], "다른 종류(충돌)는 그대로"
    assert (got[a1]["notHelpful"], got[a1]["notHelpfulHost"], got[a2]["notHelpfulHost"]) == (2, 1, 0)
    rec62 = store.assistant_record(conn, m6)
    kept = sorted(a["text"] for a in rec62["a1"]["alerts"])
    assert rec62["notHelpfulDropped"] == 2 and rec62["quiet"] == 1, rec62
    assert kept == sorted(["conflict 3", "missing_owner_or_due 2", "missing_owner_or_due 4", "missing_owner_or_due 5"]), \
        "진행자가 누른 a0·a1 만 빠지고, 참석자만 누른 a2·조용히 둔 a4 는 ② 에 넘긴다"
assert {a["id"]: a["quiet"] for a in alerts(cl6, m6)["alerts"]}[a4] is True, "API 도 quiet 를 돌려준다"

# ---- 7) 모델이 터져도 서버는 계속 돌고 실행이 failed 로 남는다 ----
cl7, pool7, live7, _ = make(Scripted(RuntimeError("총 호출 상한")))
m7 = meeting(cl7, "모델 오류")
put(cl7, m7, board(1, 4, [T1]))
assert live7.wait_idle(20)
r7 = runs(pool7, m7)
assert len(r7) == 1 and r7[0]["status"] == "failed" and r7[0]["error"] == "RuntimeError", r7
assert alerts(cl7, m7)["alerts"] == []
put(cl7, m7, board(2, 5, [T1, T2]))                           # 일꾼 스레드가 살아 있다
assert live7.wait_idle(20)
assert len(runs(pool7, m7)) == 2

# ---- 8) 판단할 후보가 없으면 실행 기록을 만들지 않는다 ----
cl8, pool8, live8, _ = make(Seen())
m8 = meeting(cl8, "빈 보드")
put(cl8, m8, board(1, 4, []))
assert live8.wait_idle(20)
assert runs(pool8, m8) == [] and alerts(cl8, m8) == {"alerts": [], "rechecks": []}
assert cl8.get(f"/wherewe/meetings/{m8}/assistant-decisions").json() == {"decisions": []}

# ---- 8-1) '안 함'으로 거른 판단도 이유와 함께 남는다 (알림·보류 표에는 없음, 화면 E1 용) ----
cl81, pool81, live81, _ = make(Scripted({"decision": "안 함", "reason": "결정이 아니라 일정 이야기예요"}))
m81 = meeting(cl81, "안 함")
put(cl81, m81, board(1, 4, [T1]))
assert live81.wait_idle(20)
assert alerts(cl81, m81) == {"alerts": [], "rechecks": []}
d81 = cl81.get(f"/wherewe/meetings/{m81}/assistant-decisions").json()["decisions"]
assert len(d81) == 1 and d81[0]["decision"] == "안 함" and d81[0]["reason"] == "결정이 아니라 일정 이야기예요", d81
assert d81[0]["runId"] == runs(pool81, m81)[0]["id"] and d81[0]["itemText"] == "포스터 제작"
with pool81.connection() as conn:                            # ② 가 받는 ① 기록은 그대로 (판단 기록은 넘기지 않는다)
    assert store.assistant_record(conn, m81)["why"] == "not_finished"

# ---- 9) 지난 회의록 검색: 앞선 회의록이 이어진 때만 연결되고, 실패해도 계속한다 ----
class Spy:
    def __init__(self, boom=None):
        self.calls, self.boom = [], boom

    def __call__(self, ws, docs, query, k):
        self.calls.append([d["docId"] for d in docs])
        if self.boom:
            raise self.boom
        return []


spy = Spy()
cl9, pool9, live9, _ = make(Seen(), search=spy)
prev = cl9.post("/wherewe/meetings", json={"title": "지난", "series": "A", "meetingDate": "2026-11-01"}).json()["id"]
cl9.put(f"/wherewe/meetings/{prev}/minutes-doc", json={"docId": 501})
m9 = meeting(cl9, "이번", series="A")
dec = {"decisionPointId": 1, "status": "DECIDED", "decisionText": "정원은 30명으로 정한다", "evidenceSeqs": [2]}
b9 = board(1, 4, []); b9["agendas"][0]["decisionPoints"] = [dec]
put(cl9, m9, b9)
assert live9.wait_idle(20)
assert spy.calls and all(c == [501] for c in spy.calls), spy.calls
spy_b = Spy(boom=ConnectionError("x"))
cl9b, pool9b, live9b, _ = make(Seen(), search=spy_b)
prev = cl9b.post("/wherewe/meetings", json={"title": "지난", "series": "A", "meetingDate": "2026-11-01"}).json()["id"]
cl9b.put(f"/wherewe/meetings/{prev}/minutes-doc", json={"docId": 502})
m9b = meeting(cl9b, "이번", series="A")
put(cl9b, m9b, b9)
assert live9b.wait_idle(20)
assert runs(pool9b, m9b) and runs(pool9b, m9b)[0]["status"] == "done", "검색이 실패해도 실행은 끝난다"

# ---- 10) 종료 훅: ② 보다 먼저 ① 마무리가 불린다. ① 마무리가 터져도 ② 는 돈다 ----
order = []


class Reg:
    def wait_idle(self, key, t): return True


class Pub:
    def wait_idle(self, t): return True


_after_end(Reg(), Pub(), "1", 1, lambda m: order.append("end"), lambda m: order.append("review"), 1.0, lambda m: order.append("finish"))
assert order == ["end", "finish", "review"], order
order.clear()


def boom(m):
    raise ValueError("x")


_after_end(Reg(), Pub(), "1", 1, lambda m: order.append("end"), lambda m: order.append("review"), 1.0, boom)
assert order == ["end", "review"], order

# ---- 10-2) 팀 처리가 상한 안에 안 끝나면, 끝 처리 뒤에도 기다렸다가 끝나면 늦은 반영을 한 번 한다 (12-16, docs/LATE_TEAM_FINISH.md) ----
class LateReg:
    def __init__(self, answers): self.answers, self.asked = list(answers), []
    def wait_idle(self, key, t):
        self.asked.append(t)
        return self.answers.pop(0)


order.clear()
lr = LateReg([False, True])                                         # 상한(1초) 안에 안 끝남 → 더 기다리면 끝남
_after_end(lr, Pub(), "1", 1, lambda m: order.append("end"), lambda m: order.append("review"), 1.0,
           lambda m: order.append("finish"), lambda m: order.append("late"), 9.0)
assert order == ["end", "finish", "review", "late"] and lr.asked == [1.0, 9.0], (order, lr.asked)
order.clear()
_after_end(Reg(), Pub(), "1", 1, lambda m: order.append("end"), lambda m: order.append("review"), 1.0,
           lambda m: order.append("finish"), lambda m: order.append("late"), 9.0)
assert order == ["end", "finish", "review"], "상한 안에 끝났으면 늦은 반영 없음"
order.clear()
_after_end(LateReg([False, False]), Pub(), "1", 1, lambda m: order.append("end"), lambda m: order.append("review"), 1.0,
           lambda m: order.append("finish"), lambda m: order.append("late"), 9.0)
assert order == ["end", "finish", "review"], "더 기다려도 안 끝나면 늦은 반영 없음"
order.clear()

# ---- 10-1) 끝 처리 중에 서버가 다시 켜졌으면 켤 때 이어서 돌린다 (12-16, docs/AFTER_END_RECOVER.md) ----
from wherewe.api.on_end import recover
clr, poolr, liver, _ = make(Seen())
ra, rb, rc, rd, re_ = (meeting(clr, t) for t in ("아무것도 안 돎", "② 만 빠짐", "다 돎", "오래전에 끝남", "안 끝남"))
with poolr.connection() as conn:
    for mid in (ra, rb, rc, rd):
        store.mark_ended(conn, mid)
    conn.execute("UPDATE wherewe_meetings SET ended_at = now() - interval '2 days' WHERE id = %s", (rd,))
    for mid, kinds in ((rb, ["gap_todos"]), (rc, ["gap_todos", "review"])):
        for k in kinds:
            store.finish_run(conn, store.start_run(conn, k, mid, "x"), "done", "finished")
calls, pend = [], []
got = recover(poolr, 6, gap=lambda m: calls.append(("gap", m)), finish=lambda m: calls.append(("finish", m)),
              review=lambda m: calls.append(("review", m)), mark_pending=lambda m, on: pend.append((m, on)))
assert calls == [("gap", ra), ("finish", ra), ("review", ra), ("finish", rb), ("review", rb)], calls
assert pend == [(ra, True), (ra, False)] and [m for m, _ in got] == [ra, rb], (pend, got)
assert recover(poolr, 0, review=lambda m: 1 / 0) == [], "0 이면 끈다"
def boom(m):
    raise RuntimeError("x")
calls = []
assert [m for m, _ in recover(poolr, 6, gap=boom, finish=lambda m: calls.append(m), review=None)] == [ra], "② 가 꺼져 있으면 ② 만 빠진 회의는 할 일이 없다"
assert calls == [ra], "찾기가 실패해도 다음 단계는 돈다"
print("끝 처리 이어서 돌리기 시험 통과")

# ---- 11) 회의마다 따로 돈다 ----
cl11, pool11, live11, _ = make(Seen())
ma, mb = meeting(cl11, "가"), meeting(cl11, "나")
put(cl11, ma, board(1, 4, [T1])); put(cl11, mb, board(1, 4, [T2]))
assert live11.wait_idle(20)
assert [x["evidenceSeqs"] for x in alerts(cl11, ma)["alerts"]] == [[3]] and [x["evidenceSeqs"] for x in alerts(cl11, mb)["alerts"]] == [[4]]

# ---- 12) 새 발언 읽기(scan): 보드가 읽은 줄까지 6줄씩, 끝나면 남은 줄. 보드에 없는 할 일을 알린다 (12-09) ----
class ScanLLM:
    """새 발언 읽기 지시문에만 답한다. 창 안에 '간식' 줄이 있으면 그 줄을 담당 없음으로 알린다. 후보 판단은 '안 함'."""
    model = "scan-fake"

    def __init__(self):
        self.windows = []

    def generate(self, system, user, timeout_s):
        import re
        seqs = [int(x) for x in re.findall(r"^\[(\d+)\] ", user.split("[보드]")[0], re.M)]
        if system.startswith("아래 새 발언"):
            self.windows.append(seqs)
            hit = [q for q in seqs if f"[{q}] 간식" in user]
            return Reply(json.dumps({"claims": [{"seq": q, "kind": "task"} for q in hit]}), input_tokens=50, output_tokens=10)
        if system.startswith("새 발언(창)"):
            hit = [q for q in seqs if f"[{q}] 간식" in user]
            al = [{"kind": "missing_owner_or_due", "text": "간식 담당이 아직 안 나왔어요", "evidence_seqs": [q], "reason": "누가 할지 없음",
                   "item_id": f"scan@{seqs[0]}", "missing": ["owner"]} for q in hit]
            return Reply(json.dumps({"alerts": al}, ensure_ascii=False), input_tokens=50, output_tokens=10)
        return Reply(json.dumps({"decision": "안 함", "reason": "후보는 시험 대상 아님"}, ensure_ascii=False), input_tokens=10, output_tokens=5)


L12 = [f"이야기 {i}" for i in range(1, 13)] + ["간식 주문도 해야 해요"]          # 13줄, 마지막 줄이 보드에 없는 할 일
llm12 = ScanLLM()
cl12, pool12, live12, _ = make(llm12, scan=True)
m12 = meeting(cl12, "새 발언 읽기", lines=L12)
put(cl12, m12, board(1, 8, []))                                    # 8줄까지 읽은 보드 → 1~6 한 창만 (7~8 은 6줄이 안 참)
assert live12.wait_idle(20)
assert llm12.windows == [[1, 2, 3, 4, 5, 6]], llm12.windows
put(cl12, m12, board(2, 13, []))                                   # 13줄까지 → 7~12 한 창. 13 은 아직
assert live12.wait_idle(20)
assert llm12.windows[1:] == [[7, 8, 9, 10, 11, 12]], llm12.windows
assert alerts(cl12, m12)["alerts"] == []
out12 = live12.finish(m12)                                         # 끝나면 남은 13 한 줄도 읽는다
assert llm12.windows[2:] == [[13]] and out12["alerts"] == 1, (llm12.windows, out12)
a12 = alerts(cl12, m12)["alerts"]
assert len(a12) == 1 and a12[0]["itemId"] == "scan@13" and a12[0]["evidenceSeqs"] == [13] and a12[0]["kind"] == "missing_owner_or_due", a12
d12 = cl12.get(f"/wherewe/meetings/{m12}/assistant-decisions").json()["decisions"]
assert [d["itemType"] for d in d12] == ["scan", "scan", "scan"] and d12[-1]["decision"] == "알림" and d12[0]["raw"], d12
assert [d["decision"] for d in d12[:2]] == ["안 함", "안 함"] and d12[0]["reason"] == "비교하거나 알릴 줄이 없음", d12
with pool12.connection() as conn:                                  # ② 가 받는 ① 기록에 새 발언 읽기 알림도 들어간다
    rec12 = store.assistant_record(conn, m12)
assert rec12["why"] == "used" and [x["evidenceSeqs"] for x in rec12["a1"]["alerts"]] == [[13]], rec12
assert len(runs(pool12, m12)) == 3, "보드 두 장 + 마무리, 각각 실행 기록 하나 (새 발언 읽기는 같은 실행 안)"

# ---- 12-1) scan 을 끄면 (기본) 새 발언 읽기를 부르지 않는다 ----
llm121 = ScanLLM()
cl121, pool121, live121, _ = make(llm121)
m121 = meeting(cl121, "끔", lines=L12)
put(cl121, m121, board(1, 13, []))
assert live121.wait_idle(20)
live121.finish(m121)
assert llm121.windows == [] and alerts(cl121, m121)["alerts"] == []

# ---- 12-2) 보드 기다리기 상한 (12-15, docs/LIVE_SCAN_WAIT.md): 보드가 8줄에서 멈춰도 들어온 지 wait 가 지난 줄은 읽는다 ----
import time as _t
L122 = [f"이야기 {i}" for i in range(1, 12)] + ["간식 주문도 해야 해요", "이야기 13"]       # 12번 줄이 보드에 없는 할 일
llm122 = ScanLLM()
cl122, pool122, live122, _ = make(llm122, scan=True, wait=0.3)
m122 = meeting(cl122, "보드가 멈춤", lines=L122)
put(cl122, m122, board(1, 8, []))                                  # 보드는 8줄까지 → 바로 읽는 창은 1~6 하나
assert live122.wait_idle(20)
assert llm122.windows == [[1, 2, 3, 4, 5, 6]], llm122.windows
assert alerts(cl122, m122)["alerts"] == []
for _ in range(50):                                                # 타이머가 깨워 새 보드 없이 7~12 창을 읽는다 (13 은 6줄이 안 차 아직)
    _t.sleep(0.1)
    if live122.wait_idle(5) and len(llm122.windows) >= 2:
        break
assert llm122.windows[1:] == [[7, 8, 9, 10, 11, 12]], llm122.windows
a122 = alerts(cl122, m122)["alerts"]
assert [x["itemId"] for x in a122] == ["scan@7"] and a122[0]["evidenceSeqs"] == [12], "회의가 끝나기 전에 알림이 생긴다"
_t.sleep(0.5); assert live122.wait_idle(20)
assert len(llm122.windows) == 2, ("같은 창을 다시 읽지 않는다", llm122.windows)
out122 = live122.finish(m122)
assert llm122.windows[2:] == [[13]] and out122["alerts"] == 0, (llm122.windows, out122)
live122.notify(m122); assert live122.wait_idle(20)                # 마무리 뒤 늦게 깨워도 새 세션으로 다시 읽지 않는다
assert len(llm122.windows) == 3 and len(alerts(cl122, m122)["alerts"]) == 1, llm122.windows
assert [r["kind"] for r in runs(pool122, m122)] == ["assistant_fixed"] * 3, "보드 한 장 + 타이머 한 번 + 마무리"

# ---- 12-3) 기다림 0 이면 예전처럼 보드만 기다린다 ----
llm123 = ScanLLM()
cl123, pool123, live123, _ = make(llm123, scan=True, wait=0)
m123 = meeting(cl123, "기다림 끔", lines=L122)
put(cl123, m123, board(1, 8, []))
assert live123.wait_idle(20); _t.sleep(0.5); assert live123.wait_idle(20)
assert llm123.windows == [[1, 2, 3, 4, 5, 6]] and alerts(cl123, m123)["alerts"] == [], llm123.windows

# ---- 12-4) 일꾼 여러 개 (12-15, docs/LOAD_CHECK.md 6절): 회의 둘을 동시에, 한 회의 안은 차례로 ----
class SlowNo:
    model = "slow"
    def __init__(self):
        self.lock, self.now, self.most = threading.Lock(), 0, 0
    def generate(self, system, user, timeout_s):
        with self.lock:
            self.now += 1; self.most = max(self.most, self.now)
        _t.sleep(0.6)
        with self.lock:
            self.now -= 1
        return Reply(json.dumps({"decision": "안 함", "reason": "시험"}, ensure_ascii=False), input_tokens=1, output_tokens=1)


import threading
for workers, want in ((1, 1), (2, 2)):
    slow = SlowNo()
    pool124 = make_pool(URL, max_size=4); POOLS.append(pool124)
    live124 = LiveAssistant(pool124, lambda: (slow, 5.0), workers=workers)
    app124 = FastAPI(); app124.include_router(make_router(pool124, on_board=live124.notify)); cl124 = TestClient(app124)
    m1, m2 = meeting(cl124, f"일꾼{workers}-가"), meeting(cl124, f"일꾼{workers}-나")
    put(cl124, m1, board(1, 4, [T1])); put(cl124, m2, board(1, 4, [T2]))
    assert live124.wait_idle(20)
    assert slow.most == want, (workers, slow.most)
    assert live124.wait_idle(5, m1) and live124.wait_idle(5, m2)
print("일꾼 여러 개 시험 통과 (일꾼 1 이면 차례로, 2 면 두 회의를 동시에)")

# ---- 14) 서버를 다시 켜도 이미 한 판단을 되풀이하지 않는다 (12-16, docs/ASSISTANT_RESTART.md) ----
class RestartLLM(ScanLLM):
    """새 발언 읽기는 ScanLLM 과 같다. 후보 판단: todo@3 은 알림, todo@4 는 hold 면 보류(99줄 뒤), 아니면 알림 (다시 켠 서버의 마무리)."""
    def __init__(self, hold=True):
        super().__init__()
        self.judged, self.hold = [], hold

    def generate(self, system, user, timeout_s):
        import re
        m = re.search(r"번호 (todo@\d+)", user)
        if not m or system.startswith("아래 새 발언") or system.startswith("새 발언(창)"):
            return super().generate(system, user, timeout_s)
        key = m.group(1)
        self.judged.append(key)
        if key == "todo@3":
            r = {"decision": "알림", "kind": "missing_owner_or_due", "text": "포스터 담당이 없어요", "evidence_seqs": [3], "reason": "비어 있음", "missing": ["owner"]}
        elif self.hold:
            r = {"decision": "보류", "reason": "더 봐요", "recheck_after_seq": 99}
        else:
            r = {"decision": "알림", "kind": "missing_owner_or_due", "text": "예산안 담당이 없어요", "evidence_seqs": [4], "reason": "끝까지 비어 있음", "missing": ["owner"]}
        return Reply(json.dumps(r, ensure_ascii=False), input_tokens=10, output_tokens=5)


L14 = [f"이야기 {i}" for i in range(1, 15)]
L14[2], L14[3], L14[4] = "포스터는 누가 만들지 정해야 해요", "예산안도 정리해야 해요", "간식 주문도 해야 해요"
llm14a = RestartLLM()
cl14, pool14, live14, _ = make(llm14a, scan=True)
m14 = meeting(cl14, "다시 켜기", lines=L14)
put(cl14, m14, board(1, 8, [T1, T2]))                              # 후보 todo@3 알림, todo@4 보류, 새 발언 1~6 창에서 간식 알림
assert live14.wait_idle(20)
assert sorted(llm14a.judged) == ["todo@3", "todo@4"] and llm14a.windows == [[1, 2, 3, 4, 5, 6]], (llm14a.judged, llm14a.windows)
assert sorted(a["itemId"] for a in alerts(cl14, m14)["alerts"]) == ["scan@1", "todo@3"], alerts(cl14, m14)
llm14b = RestartLLM(hold=False)                                            # 다시 켠 서버: 같은 DB, 새 LiveAssistant
cl14b, pool14b, live14b, _ = make(llm14b, scan=True)
put(cl14b, m14, board(2, 14, [T1, T2]))
assert live14b.wait_idle(20)
assert llm14b.windows == [[7, 8, 9, 10, 11, 12]], ("이미 읽은 창을 다시 읽지 않는다", llm14b.windows)
assert llm14b.judged == [], ("처리한 후보·때가 안 된 보류는 다시 판단하지 않는다", llm14b.judged)
assert len(alerts(cl14b, m14)["alerts"]) == 2, alerts(cl14b, m14)
out14 = live14b.finish(m14)                                        # 다시 켜기 전의 보류(todo@4)도 마무리한다
assert llm14b.judged == ["todo@4"] and llm14b.windows[1:] == [[13, 14]], (llm14b.judged, llm14b.windows)
a14 = alerts(cl14b, m14)["alerts"]
assert sorted(a["itemId"] for a in a14) == ["scan@1", "todo@3", "todo@4"], a14
with pool14b.connection() as conn:
    rec14 = store.assistant_record(conn, m14)
    restored = store._one(conn, "SELECT c.result FROM wherewe_tool_calls c JOIN wherewe_agent_runs r ON r.id = c.run_id "
                                "WHERE r.meeting_id = %s AND c.tool = 'restore_state'", (m14,))
assert rec14["why"] == "used" and rec14["a1"]["held"] == [] and len(rec14["a1"]["alerts"]) == 3, rec14
assert restored and restored["result"] == {"alerts": 2, "handled": 1, "held": 1, "scannedSeq": 6}, restored
# 14-1) 다시 켠 뒤 보드 없이 바로 회의가 끝나도 되살려 마무리한다 (예전에는 세션이 없어 마무리를 건너뛰어 ② 가 ① 기록을 못 받음)
llm141a = RestartLLM()
cl141, pool141, live141, _ = make(llm141a, scan=True)
m141 = meeting(cl141, "다시 켜고 바로 끝", lines=L14)
put(cl141, m141, board(1, 8, [T1, T2]))
assert live141.wait_idle(20)
llm141b = RestartLLM(hold=False)
_, pool141b, live141b, _ = make(llm141b, scan=True)
out141 = live141b.finish(m141)
assert out141 and llm141b.judged == ["todo@4"] and llm141b.windows == [[7, 8, 9, 10, 11, 12], [13, 14]], (out141, llm141b.judged, llm141b.windows)
assert live141b.finish(m141) is None, "마무리는 한 번만"
_, _, live141c, _ = make(RestartLLM(hold=False), scan=True)
assert live141c.finish(m141) is None, "또 다시 켠 서버도 이미 마무리한 회의는 건너뛴다 (DB 의 마무리 표시)"
with pool141b.connection() as conn:
    rec141 = store.assistant_record(conn, m141)
assert rec141["why"] == "used" and rec141["a1"]["held"] == [] and len(rec141["a1"]["alerts"]) == 3, rec141
print("다시 켜기 시험 통과 (창·후보 되풀이 없음, 알림 겹침 없음, 보류 마무리, 보드 없이 끝나도 마무리, 마무리는 한 번)")

# ---- 14-2) 마무리한 회의에 팀의 마지막 보드가 늦게 오면, 새 후보만 마무리 판단한다 (12-16, docs/LATE_TEAM_FINISH.md) ----
llm142 = RestartLLM(hold=False)
cl142, pool142, live142, _ = make(llm142)
m142 = meeting(cl142, "늦은 마지막 보드", lines=L14)
assert live142.late(m142) is None, "마무리한 적 없는 회의는 건드리지 않는다"
put(cl142, m142, board(1, 8, [T1]))
assert live142.wait_idle(20)
live142.finish(m142)
assert llm142.judged == ["todo@3"], llm142.judged
put(cl142, m142, board(2, 14, [T1, T2]))                           # 마무리 뒤 늦게 온 보드: 새 후보 todo@4
assert live142.wait_idle(20) and llm142.judged == ["todo@3"], "마무리한 회의는 보드가 와도 보통 처리는 안 한다"
out142 = live142.late(m142)
assert out142 and out142["alerts"] == 1 and llm142.judged == ["todo@3", "todo@4"], (out142, llm142.judged)
with pool142.connection() as conn:
    rec142 = store.assistant_record(conn, m142)
    ends = store._all(conn, "SELECT c.result FROM wherewe_tool_calls c JOIN wherewe_agent_runs r ON r.id = c.run_id "
                            "WHERE r.meeting_id = %s AND c.tool = 'end_of_meeting'", (m142,))
assert len(ends) == 2 and rec142["why"] == "used" and rec142["a1"]["held"] == [] and len(rec142["a1"]["alerts"]) == 2, (ends, rec142)
assert live142.late(m142)["alerts"] == 0 and llm142.judged == ["todo@3", "todo@4"], "다시 불러도 판단한 후보는 다시 안 본다"
print("늦은 마지막 보드 시험 통과 (새 후보만 마무리 판단, 마무리 표시 다시, 되풀이 없음)")

# ---- 13) 실행 기록의 시작 시각은 판단을 시작한 때다 (기록은 판단 뒤에 남겨도 걸린 시간이 맞아야 운영 지표로 쓴다) ----
import time


class Slow(Scripted):
    def generate(self, system, user, timeout_s):
        time.sleep(0.3)
        return super().generate(system, user, timeout_s)


cl13, pool13, live13, _ = make(Slow({"decision": "안 함", "reason": "느린 모델"}))
m13 = meeting(cl13, "느림")
put(cl13, m13, board(1, 4, [T1]))
assert live13.wait_idle(20)
with pool13.connection() as conn:
    took = store._one(conn, "SELECT extract(epoch FROM finished_at - started_at)::float AS s, llm_calls FROM wherewe_agent_runs "
                            "WHERE meeting_id = %s ORDER BY id LIMIT 1", (m13,))
assert took["llm_calls"] >= 1 and took["s"] >= 0.3 * took["llm_calls"] - 0.05, took

for p in POOLS:
    p.close()
print("통과: 보드 저장 → 자동 ①, 중복 없음, stale 무시, 보류·재확인, 마무리, 모델 오류, 빈 보드, 검색 범위·실패, 종료 훅 순서, 회의 분리, 새 발언 읽기·보드 기다리기 상한, 실행 시각")
