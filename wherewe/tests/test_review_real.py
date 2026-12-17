"""② 진짜 연결과 종료 훅 시험. 실제 Postgres 필요. 모델·검색은 가짜를 끼운다 (돈·모델 다운로드 없음).
실행: python wherewe/tests/test_review_real.py   (WHEREWE_TEST_DATABASE_URL, DB 이름은 test 로 끝나야 함)
"""
import json, pathlib, sys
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
from wherewe.api.real_ai import RealAI
from wherewe.api.on_end import install
from wherewe.team_api import Reply

with connect(URL) as c:
    migrate(c)
    c.execute("TRUNCATE wherewe_meetings, wherewe_agent_runs, wherewe_answers RESTART IDENTITY CASCADE")

POOLS = []


def _fail_hook(t, v, tb):                       # 시험이 중간에 실패해도 풀을 닫아 프로세스가 끝나게 한다 (실패 내용도 바로 보인다)
    import traceback
    traceback.print_exception(t, v, tb)
    for p in POOLS:
        p.close()


sys.excepthook = _fail_hook


class ScriptedLLM:
    def __init__(self, *replies):
        self.replies = list(replies)

    def generate(self, system, user, timeout_s):
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return Reply(json.dumps(r, ensure_ascii=False), input_tokens=100, output_tokens=20)


class SpySearch:
    def __init__(self, hits=None, boom=None):
        self.calls, self.hits, self.boom = [], hits or [], boom

    def __call__(self, workspace_id, docs, query, k):
        self.calls.append({"docIds": [d["docId"] for d in docs], "query": query})
        if self.boom:
            raise self.boom
        return self.hits


def make(llm, search, real_review=True):
    pool = make_pool(URL, max_size=3)
    POOLS.append(pool)
    ai = RealAI(llm=llm, timeout_s=5, search=search, real_ask=False, real_review=real_review)
    app = FastAPI()
    app.include_router(make_router(pool, ai=ai))
    return TestClient(app), pool, ai


LINES = ["장소는 시청 앞 광장으로 해요", "정원은 30명으로 가요", "포스터는 누가 만들지 정해야 해요", "예산 얘기는 다음에 해요"]
BOARD = {"version": 3, "basedOnSeq": 4, "agendas": [{
    "agendaId": 1, "status": "DECIDED",
    "decisionPoints": [
        {"decisionPointId": 1, "status": "DECIDED", "decisionText": "정원은 30명으로 정한다", "evidenceSeqs": [2]},
        {"decisionPointId": 2, "status": "DECISION_CHECK", "decisionText": "장소는 광장으로 한다", "evidenceSeqs": [1]},
        {"decisionPointId": 3, "status": "DECIDED", "decisionText": "예산은 500만원으로 한다", "evidenceSeqs": [4]}],
    "todos": [{"id": "t1", "task": "포스터 제작", "assigneeName": "", "dueText": "", "evidenceSeqs": [3]}]}]}
HIT = {"doc": 102, "title": "A-2 (2026-11-08)", "text": "정원은 50명으로 정했습니다", "score": 0.8}
CONFLICT = {"conflicts": [{"decision": 0, "text": "지난 회의에서는 50명이었는데 이번에는 30명으로 나와 달라 보여요",
                           "past_ref": "정원은 50명으로 정했습니다", "evidence_seqs": [2]}]}


def meeting(cl, title, series=None, date=None, doc=None, lines=(), board=None):
    body = {"title": title, **({"series": series} if series else {}), **({"meetingDate": date} if date else {})}
    mid = cl.post("/wherewe/meetings", json=body).json()["id"]
    if lines:
        cl.post(f"/wherewe/meetings/{mid}/utterances", json={"lines": [{"seq": i + 1, "text": t} for i, t in enumerate(lines)]})
    if doc:
        cl.put(f"/wherewe/meetings/{mid}/minutes-doc", json={"docId": doc})
    if board:
        assert cl.put(f"/internal/meetings/{mid}/agenda-board", json=board).status_code == 200
    return mid


def run(cl, mid):
    out = cl.post(f"/wherewe/meetings/{mid}/review/run").json()
    return out, cl.get(f"/wherewe/meetings/{mid}/review-items").json()["items"], cl.get(f"/wherewe/runs/{out['runId']}").json()


# ---- 1) 보드가 아직 없으면 실패로 남기고 이전 목록은 건드리지 않는다 ----
cl0, pool0, _ = make(ScriptedLLM(), SpySearch(), real_review=False)
m0 = meeting(cl0, "보드 없음", lines=LINES)
run(cl0, m0)                                                  # 가짜 ② 가 목록 한 줄을 남긴다
before = cl0.get(f"/wherewe/meetings/{m0}/review-items").json()["items"]
assert len(before) == 1 and before[0]["target"].startswith("[시험용]")
cl1, _, _ = make(ScriptedLLM(), SpySearch())
out, items, rn = run(cl1, m0)
assert out["status"] == "failed" and out["errorCode"] == "LookupError" and out["count"] == 0
assert items == before, "실패하면 이전 확인 목록이 그대로 남는다"
assert rn["status"] == "failed" and rn["stop_reason"] == "error" and rn["error"] == "LookupError" and rn["kind"] == "review"

# ---- 2) 정상 실행: 코드가 모으는 것 + 충돌 확인 + 기록 ----
llm, spy = ScriptedLLM(CONFLICT), SpySearch([HIT])
cl, pool, _ = make(llm, spy)
meeting(cl, "A-2", "A", "2026-11-08", 102)
meeting(cl, "A-미래", "A", "2026-11-20", 103)
cur = meeting(cl, "A-현재", "A", "2026-11-10", lines=LINES, board=BOARD)
out, items, rn = run(cl, cur)
kinds = sorted(i["kind"] for i in items)
assert out["status"] == "done" and kinds == ["citation", "conflict", "open_todo", "weak"], kinds
by = {i["kind"]: i for i in items}
assert by["open_todo"]["target"] == "포스터 제작" and "owner" in by["open_todo"]["why"] and by["open_todo"]["evidenceSeqs"] == [3]
assert by["weak"]["target"] == "장소는 광장으로 한다" and by["citation"]["evidenceSeqs"] == [4] and "500" in by["citation"]["why"]
assert "달라 보여요" in by["conflict"]["target"] and by["conflict"]["evidenceSeqs"] == [2]
assert all(i["runId"] == out["runId"] for i in items)
assert {c["docIds"][0] for c in spy.calls} == {102} and len(spy.calls) == 2, f"결정 2개를 검색, 범위는 앞선 회의 문서만: {spy.calls}"
assert [t["tool"] for t in rn["toolCalls"]] == ["get_board", "get_utterances", "get_assistant_record", "get_previous_todos", "verify_citation",
                                               "search_past_minutes", "save_review_list"]
vc = rn["toolCalls"][4]
assert vc["input"]["sentences"] >= 1 and 0 <= vc["result"]["supported"] <= vc["input"]["sentences"], vc
assert all(set(w) == {"evidenceSeqs", "missingCount"} for w in vc["result"]["weak"]), "근거 확인 기록에도 글은 안 남긴다"
assert rn["toolCalls"][2]["result"] == {"used": False, "why": "no_assistant", "alerts": 0, "held": 0, "notHelpfulDropped": 0, "quiet": 0}, "① 이 안 돌았으면 넘기지 않는다"
assert rn["status"] == "done" and rn["llm_calls"] == 1 and rn["input_tokens"] == 100 and rn["output_tokens"] == 20
assert "정원은 50명" not in json.dumps(rn["toolCalls"], ensure_ascii=False), "검색 기록에 본문은 안 남긴다"
assert not any(i["target"].startswith("[시험용]") for i in items)

# ---- 3) 다시 돌리면 덮어쓴다 (쌓이지 않음) ----
cl_b, _, _ = make(ScriptedLLM(CONFLICT), SpySearch([HIT]))
out2, items2, _ = run(cl_b, cur)
assert len(items2) == 4 and all(i["runId"] == out2["runId"] for i in items2)

# ---- 4) 모델 오류 → 실패, 이전 목록 그대로 ----
cl_c, _, _ = make(ScriptedLLM(RuntimeError("모델 시간 초과")), SpySearch([HIT]))
out3, items3, rn3 = run(cl_c, cur)
assert out3["status"] == "failed" and out3["errorCode"] == "RuntimeError" and rn3["status"] == "failed" and rn3["llm_calls"] == 1
assert [i["id"] for i in items3] == [i["id"] for i in items2], "실패해도 직전 성공한 목록은 남는다"

# ---- 5) 검색이 실패해도 나머지 확인은 계속한다 (충돌만 빈다) ----
cl_d, _, _ = make(ScriptedLLM(), SpySearch(boom=ConnectionError("검색 DB 꺼짐")))
out4, items4, rn4 = run(cl_d, cur)
assert out4["status"] == "done" and sorted(i["kind"] for i in items4) == ["citation", "open_todo", "weak"]
st = [t for t in rn4["toolCalls"] if t["tool"] == "search_past_minutes"][0]
assert st["error"] == "검색 일부 실패" and st["result"]["errors"] == 2

# ---- 6) 지난 회의록이 없는 회의: 검색 없이 돈다 ----
spy6 = SpySearch([HIT])
cl_e, _, _ = make(ScriptedLLM(), spy6)
solo = meeting(cl_e, "혼자", lines=LINES, board=BOARD)
out5, items5, rn5 = run(cl_e, solo)
assert spy6.calls == [] and "search_past_minutes" not in [t["tool"] for t in rn5["toolCalls"]]
assert sorted(i["kind"] for i in items5) == ["citation", "open_todo", "weak"]

# ---- 6-1) ① 의 기록을 넘겨받는다: 끝까지 마친 ① 이면 ① 의 알림·보류만 올리고, 아니면 빈 담당·기한을 전부 본다 ----
ALERT = {"kind": "missing_owner_or_due", "text": "포스터 담당이 아직 안 나왔어요", "evidenceSeqs": [3], "reason": "담당 빈칸",
         "itemId": "todo@3", "atSeq": 4}


def with_assistant(title, alerts=(), held=(), end=True, model_errors=0, failed=False):
    mid = meeting(cl_e, title, lines=LINES, board=BOARD)
    with pool.connection() as conn:
        rid = store.start_run(conn, "assistant_fixed", mid, "scripted")
        for a in alerts:
            store.add_alert(conn, mid, rid, a)
        if end:
            store.log_tool_call(conn, rid, 1, "end_of_meeting", {}, {"held": list(held), "modelErrors": model_errors})
        store.finish_run(conn, rid, "failed" if failed else "done", "error" if failed else "finished")
    return mid


def record(rn):
    return [t for t in rn["toolCalls"] if t["tool"] == "get_assistant_record"][0]["result"]


m61 = with_assistant("① 끝까지", alerts=[ALERT], held=["dp@2"])
out61, items61, rn61 = run(cl_e, m61)
assert record(rn61) == {"used": True, "why": "used", "alerts": 1, "held": 1, "notHelpfulDropped": 0, "quiet": 0}, record(rn61)
by61 = {i["kind"]: i for i in items61}
assert sorted(i["kind"] for i in items61) == ["citation", "held", "open_todo", "weak"], items61
assert by61["open_todo"]["target"] == ALERT["text"] and by61["open_todo"]["why"].startswith("①이 회의 중 알림"), "빈 담당은 ① 의 알림 글로 올라간다"
assert by61["held"]["target"] == "장소는 광장으로 한다" and by61["held"]["evidenceSeqs"] == [1], "결정 후보 키도 글로 보인다"

m62 = with_assistant("① 이 다 거름")                     # ① 이 알림도 보류도 없이 끝냄 → 빈 담당도 다시 올리지 않는다
_, items62, rn62 = run(cl_e, m62)
assert record(rn62)["used"] and sorted(i["kind"] for i in items62) == ["citation", "weak"], items62

for title, kw, why in [("① 마무리 전", {"end": False}, "not_finished"),
                       ("① 모델 오류", {"model_errors": 1}, "assistant_errors"),
                       ("① 실행 실패", {"failed": True}, "assistant_errors")]:
    mx = with_assistant(title, alerts=[ALERT], **kw)
    _, itx, rnx = run(cl_e, mx)
    assert record(rnx) == {"used": False, "why": why, "alerts": 0, "held": 0, "notHelpfulDropped": 0, "quiet": 0}, (title, record(rnx))
    ot = [i for i in itx if i["kind"] == "open_todo"]
    assert len(ot) == 1 and ot[0]["target"] == "포스터 제작", f"{title}: 빈 담당·기한을 전부 다시 본다"

m66 = with_assistant("가짜 ① 섞임", alerts=[ALERT])           # 시험용 가짜 ① 의 알림은 넘기지 않는다
assert cl_e.post(f"/wherewe/meetings/{m66}/assistant/run").status_code == 200
_, items66, rn66 = run(cl_e, m66)
assert record(rn66)["used"] and record(rn66)["alerts"] == 1, record(rn66)
assert not any("[시험용]" in i["target"] for i in items66)

# ---- 6-2) 지난 회의 할 일: 같은 모임 바로 앞 회의의 마지막 보드에서 가져와 ② 가 오늘 이어 가는지 본다 ----
class RecLLM(ScriptedLLM):
    def __init__(self, *replies):
        super().__init__(*replies)
        self.prompts = []

    def generate(self, system, user, timeout_s):
        self.prompts.append(user)
        return super().generate(system, user, timeout_s)


def todo_board(*todos):
    return {"version": 1, "basedOnSeq": 1, "agendas": [{"agendaId": 1, "status": "DECIDED", "decisionPoints": [], "todos": [
        {"id": f"p{i}", "task": t, "assigneeName": who, "dueText": due, "evidenceSeqs": [1]} for i, (t, who, due) in enumerate(todos)]}]}


CARRY = {"items": [{"todo": "포스터 제작 (담당 민지, 기한 금요일)", "state": "ongoing", "evidence_seqs": [3]},
                   {"todo": "예산안 정리", "state": "done", "evidence_seqs": [4]},
                   {"todo": "없는 줄 근거", "state": "ongoing", "evidence_seqs": [99]}]}
llm7 = RecLLM(CARRY)
cl_f, _, _ = make(llm7, SpySearch())
c1 = meeting(cl_f, "C-1", "C", "2026-11-01", lines=["첫 줄"], board=todo_board(("포스터 제작", "민지", "금요일"), ("예산안 정리", "", "")))
meeting(cl_f, "D-1", "D", "2026-11-02", lines=["첫 줄"], board=todo_board(("다른 모임 할 일", "", "")))
c2 = meeting(cl_f, "C-2", "C", "2026-11-08", lines=LINES, board=BOARD)
meeting(cl_f, "C-3", "C", "2026-11-15", lines=["첫 줄"], board=todo_board(("미래 할 일", "", "")))
out7, items7, rn7 = run(cl_f, c2)
pt = [t for t in rn7["toolCalls"] if t["tool"] == "get_previous_todos"][0]["result"]
assert pt == {"meetingId": c1, "source": "board", "count": 2, "skipped": 0}, pt
assert len(llm7.prompts) == 1 and "포스터 제작 (담당 민지, 기한 금요일)" in llm7.prompts[0] and "- 예산안 정리" in llm7.prompts[0]
assert "미래 할 일" not in llm7.prompts[0] and "다른 모임 할 일" not in llm7.prompts[0], "앞선 같은 모임 회의만"
# 오늘 '포스터 제작'(줄 3)은 담당이 비어 open_todo 로도 올라온다 → 같은 할 일이라 한 항목으로 묶이고 이유가 둘 다 남는다
co = [i for i in items7 if "지난 회의 할 일을 이어서 진행 중" in i["why"]]
assert len(co) == 1 and co[0]["kind"] == "open_todo" and co[0]["target"] == "포스터 제작" and co[0]["evidenceSeqs"] == [3], co
assert co[0]["why"].endswith("비어 있음 · 지난 회의 할 일을 이어서 진행 중"), co
assert len([i for i in items7 if i["kind"] in ("open_todo", "carry_over")]) == 1, items7
assert out7["status"] == "done" and rn7["llm_calls"] == 1

c0 = meeting(cl_f, "C-0", "C", "2026-10-25", lines=LINES, board=BOARD)    # 앞선 회의가 없으면 모델을 부르지 않는다
_, items8, rn8 = run(cl_f, c0)
assert [t for t in rn8["toolCalls"] if t["tool"] == "get_previous_todos"][0]["result"] == {"meetingId": None, "source": None, "count": 0, "skipped": 0}
assert rn8["llm_calls"] == 0 and not any(i["kind"] == "carry_over" for i in items8)

# 같은 날 회의는 만든 순서로 앞뒤를 가른다 (화면에서 만든 회의는 모두 오늘 날짜)
cl_g, pool_g, _ = make(RecLLM({"items": []}), SpySearch())
e1 = meeting(cl_g, "E-1", "E", "2026-11-20", lines=["첫 줄"], board=todo_board(("현수막 주문", "", "")))
e2 = meeting(cl_g, "E-2", "E", "2026-11-20", lines=LINES, board=BOARD)
with pool_g.connection() as conn:
    assert store.previous_todos(conn, e2)["meetingId"] == e1
    assert store.previous_todos(conn, e1) is None, "나중에 만든 같은 날 회의는 앞선 회의가 아님"
_, _, rn9 = run(cl_g, e2)
assert [t for t in rn9["toolCalls"] if t["tool"] == "get_previous_todos"][0]["result"] == {"meetingId": e1, "source": "board", "count": 1, "skipped": 0}

# 앞 회의에 확정 회의록이 있으면 보드 대신 회의록의 할 일을 쓴다 (사람이 고친 담당·기한, 직접 쓴 줄, 지운 줄이 반영된다)
mdoc = [{"title": "1. 결정 사항", "items": [{"id": "d", "text": "장소는 광장", "cites": [1]}]},
        {"title": "2. 할 일", "items": [{"id": "t1", "text": "현수막 주문", "cites": [1], "isTodo": True, "owner": "지수", "due": "수요일"},
                                      {"id": "t2", "text": "자원봉사자 모집", "cites": [], "manual": True},
                                      {"id": "t3", "text": "  ", "cites": [], "manual": True}]},
        {"title": "3. 이야기 중 나온 안건", "items": [{"id": "x", "text": "QA 일정 정하기", "cites": [1], "isTodo": True, "owner": None, "due": None}]}]
mn = f"/wherewe/meetings/{e1}/minutes"
assert cl_g.put(mn, json={"doc": mdoc, "status": "draft", "baseVersion": None}).status_code == 200
with pool_g.connection() as conn:
    assert store.previous_todos(conn, e2)["source"] == "board", "초안 회의록은 쓰지 않는다"
assert cl_g.put(mn, json={"doc": mdoc, "status": "confirmed", "baseVersion": 1}).status_code == 200
with pool_g.connection() as conn:
    pv = store.previous_todos(conn, e2)
assert pv["source"] == "minutes" and pv["meetingId"] == e1, pv
assert pv["todos"] == ["현수막 주문 (담당 지수, 기한 수요일)", "자원봉사자 모집", "QA 일정 정하기"], pv["todos"]
# 보드가 없고 확정 회의록만 있는 회의도 앞 회의로 찾는다
e0 = meeting(cl_g, "E-0", "E", "2026-11-19", lines=["첫 줄"])
assert cl_g.put(f"/wherewe/meetings/{e0}/minutes", json={"doc": mdoc[1:2], "status": "confirmed", "baseVersion": None}).status_code == 200
with pool_g.connection() as conn:
    assert store.previous_todos(conn, e1)["meetingId"] == e0 and store.previous_todos(conn, e1)["source"] == "minutes"
llm_g = RecLLM({"items": []})
cl_h, _, _ = make(llm_g, SpySearch())
_, _, rn10 = run(cl_h, e2)
assert [t for t in rn10["toolCalls"] if t["tool"] == "get_previous_todos"][0]["result"] == {"meetingId": e1, "source": "minutes", "count": 3, "skipped": 0}
assert "현수막 주문 (담당 지수, 기한 수요일)" in llm_g.prompts[0] and "- 자원봉사자 모집" in llm_g.prompts[0]

# 회의 준비에서 [끝남]으로 고른 앞 회의 할 일은 ② 에 넘기지 않는다 (앞 회의가 바뀌었으면 고른 것을 쓰지 않는다)
cl_k, pool_k, _ = make(RecLLM({"items": []}), SpySearch())
k1 = meeting(cl_k, "K-1", "K", "2026-11-20", lines=["첫 줄"], board=todo_board(("현수막 주문", "", ""), ("포스터 제작", "민지", "")))
pre = cl_k.get("/wherewe/previous-todos", params={"series": "K"}).json()
assert pre == {"meetingId": k1, "title": "K-1", "source": "board", "todos": ["현수막 주문", "포스터 제작 (담당 민지)"]}, pre
assert cl_k.get("/wherewe/previous-todos", params={"series": "없는 모임"}).json()["meetingId"] is None
assert cl_k.get("/wherewe/previous-todos").status_code == 400
k2 = cl_k.post("/wherewe/meetings", json={"title": "K-2", "series": "K", "meetingDate": "2026-11-20",
                                          "carryOver": {"meetingId": k1, "done": ["현수막 주문"]}}).json()
assert k2["carryOver"] == {"meetingId": k1, "done": ["현수막 주문"]}, k2
cl_k.post(f"/wherewe/meetings/{k2['id']}/utterances", json={"lines": [{"seq": i + 1, "text": x} for i, x in enumerate(LINES)]})
cl_k.put(f"/internal/meetings/{k2['id']}/agenda-board", json=BOARD)
_, _, rn11 = run(cl_k, k2["id"])
assert [x for x in rn11["toolCalls"] if x["tool"] == "get_previous_todos"][0]["result"] == {"meetingId": k1, "source": "board", "count": 1, "skipped": 1}
with pool_k.connection() as conn:
    assert store.carry_todos(conn, k2["id"])["todos"] == ["포스터 제작 (담당 민지)"]
k3 = cl_k.post("/wherewe/meetings", json={"title": "K-3", "series": "K", "meetingDate": "2026-11-21",
                                          "carryOver": {"meetingId": 999, "done": ["포스터 제작 (담당 민지)"]}}).json()["id"]
with pool_k.connection() as conn:
    ct = store.carry_todos(conn, k3)
assert ct["meetingId"] == k2["id"] and ct["skipped"] == 0, "고를 때와 앞 회의가 다르면 고른 것을 쓰지 않는다"
for bad in ({"meetingId": 0, "done": []}, {"meetingId": k1, "done": "현수막"}, {"meetingId": k1, "done": [""]}, "x"):
    assert cl_k.post("/wherewe/meetings", json={"title": "X", "carryOver": bad}).status_code == 400, bad

# ---- 7) 종료 훅 ----
class Reg:
    def __init__(self, result):
        self.result, self.log = result, []

    def receive_event(self, path_id, msg):
        self.log.append("event")
        return self.result

    def wait_idle(self, key, timeout):
        self.log.append(f"reg_idle:{key}")
        return True


class Pub:
    def __init__(self, log):
        self.log = log

    def wait_idle(self, timeout):
        self.log.append("pub_idle")
        return True


def hooked(result, boom=False):
    reg = Reg(result)
    calls = []
    install(reg, Pub(reg.log), lambda m: (reg.log.append(f"mark:{m}"), calls.append(("mark", m))),
            lambda m: (reg.log.append(f"review:{m}"), calls.append(("review", m)), (_ for _ in ()).throw(ValueError("터짐")) if boom else None),
            wait_s=1, spawn=lambda fn: fn())
    return reg, calls


END = {"meetingId": 7, "event": "end", "atMs": 5000}
reg, calls = hooked({"accepted": True, "result": "accepted", "event": "end"})
assert reg.receive_event("7", END) == {"accepted": True, "result": "accepted", "event": "end"}
assert reg.log == ["event", "mark:7", "reg_idle:7", "pub_idle", "review:7"], f"순서: 팀 처리 → 전송 끝 → ②: {reg.log}"
reg, calls = hooked({"accepted": True, "result": "duplicate", "event": "end"})
reg.receive_event("7", END); assert calls == [], "중복 알림은 훅을 안 건다"
reg, calls = hooked({"accepted": False, "result": "ignored", "reason": "ended"})
reg.receive_event("7", END); assert calls == [], "무시된 알림은 훅을 안 건다"
reg, calls = hooked({"accepted": True, "result": "accepted", "event": "pause"})
reg.receive_event("7", {**END, "event": "pause"}); assert calls == [], "end 가 아니면 안 건다"
reg, calls = hooked({"accepted": True, "result": "accepted", "event": "end"})
reg.receive_event("m-7", {**END, "meetingId": "m-7"}); assert calls == [], "숫자가 아닌 회의 번호는 건너뛴다"
reg, calls = hooked({"accepted": True, "result": "accepted", "event": "end"}, boom=True)
assert reg.receive_event("7", END)["accepted"] is True and ("review", 7) in calls, "② 가 터져도 팀 서버 응답은 그대로"

# ---- 8) 상태가 ended 로 바뀐다 ----
mm = meeting(cl, "끝날 회의")
with pool.connection() as conn:
    assert store.get_meeting(conn, mm)["status"] == "new"
    assert store.mark_ended(conn, mm) is True
    row = store.get_meeting(conn, mm)
    assert row["status"] == "ended" and row["ended_at"] is not None
    assert store.mark_ended(conn, mm) is False, "두 번째는 바꿀 게 없음"
    assert store.mark_ended(conn, 99999) is False

for p in POOLS:
    p.close()
print("OK: ② 진짜 연결·종료 훅 시험 통과")
