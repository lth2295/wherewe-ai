"""서버의 회의 비서 (API · 제안만 만들기 · 승인한 것만 저장 · 그사이 바뀐 것) 시험. 실제 Postgres 가 필요하다. 모델은 가짜 (0원), 임베딩·검색은 안 쓴다.
실행: python wherewe/tests/test_secretary_server.py   (준비는 test_prep_server.py 와 같다)"""
import json, pathlib, sys, threading, time
from datetime import date, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from wherewe.db.db import database_url, connect, make_pool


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
from wherewe.api import store
from wherewe.api.real_ai import RealAI
from wherewe.api.routes import make_router
from wherewe.db.migrate import migrate
from wherewe.team_api import Reply

conn = connect(URL)
migrate(conn)
conn.execute("TRUNCATE wherewe_meetings, wherewe_agent_runs, wherewe_answers RESTART IDENTITY CASCADE")
TODAY = date.today()
SOON = (TODAY + timedelta(days=3)).isoformat()


def it(i, text, **kw):
    return {"id": i, "text": text, "cites": [], **kw}


def meeting(title, series, ago, todos, status="draft", lines=("가: 네",)):
    mid = store.create_meeting(conn, title, series, TODAY - timedelta(days=ago))["id"]
    store.add_utterances(conn, mid, [{"seq": i, "text": t} for i, t in enumerate(lines, 1)])
    store.save_minutes(conn, mid, [{"title": "1. 결정 사항", "items": [it("d", "연다")]}, {"title": "2. 할 일", "items": todos}], status, "기본 양식", None)
    store.mark_ended(conn, mid)
    return mid


shop = meeting("가게 2차", "가게", 7, [it("a", "간판 달기", isTodo=True, owner="준호", due="금요일", found=True), it("b", "포스터 붙이기", isTodo=True, owner=None, due=None)], lines=("민지: 포스터는 은비가 하면 어때요", "준호: 좋아요"))
club = meeting("모임 1차", "모임", 5, [it("c", "장소 예약", isTodo=True)])
done = meeting("가게 1차", "가게", 14, [it("e", "전단지 돌리기", isTodo=True)], status="confirmed")

pool = make_pool(URL, max_size=6)


def client(ai=None):
    app = FastAPI()
    app.include_router(make_router(pool, ai=ai))
    return TestClient(app)


class LLM:
    name = model = "fake-llm"

    def __init__(self, *outs):
        self.outs, self.seen = list(outs), []

    def generate(self, system, user, timeout_s):
        self.seen.append(user)
        o = self.outs.pop(0)
        if isinstance(o, Exception):
            raise o
        return Reply(json.dumps(o, ensure_ascii=False), input_tokens=100, output_tokens=10)


def real(*outs, mode="agent"):
    llm = LLM(*outs)
    return client(RealAI(llm=llm, timeout_s=5, search=lambda *a: [], real_ask=False, real_secretary=True, secretary_mode=mode)), llm


def go(cl, text="부탁"):
    r = cl.post("/wherewe/secretary/run", json={"request": text})
    assert r.status_code == 202, r.text
    for _ in range(200):
        got = cl.get(f"/wherewe/secretary/{r.json()['runId']}").json()
        if got["status"] != "running":
            return got
        time.sleep(0.03)
    raise AssertionError("끝나지 않음")


def apply(cl, got, *ids):
    r = cl.post(f"/wherewe/secretary/{got['runId']}/apply", json={"accept": list(ids)})
    assert r.status_code == 200, r.text
    return r.json()["applied"]


def calls(*cs):
    return {"calls": [{"tool": t, "args": a} for t, a in cs]}


# ---------- 형식 오류와 가짜 AI ----------
cl = client()
for body in ({}, {"request": " "}, {"request": "가" * 501}):
    assert cl.post("/wherewe/secretary/run", json=body).status_code == 400, body
assert cl.get("/wherewe/secretary/999").status_code == 404 and cl.post("/wherewe/secretary/999/apply", json={"accept": ["c1"]}).status_code == 404
n0 = len(store.list_meetings(conn))
got = go(cl, "담당 정하기")
assert got["status"] == "done" and got["request"] == "담당 정하기" and got["changes"][0]["agendas"] == ["가게 포스터 붙이기", "모임 장소 예약"], got
assert len(store.list_meetings(conn)) == n0, "제안만으로는 아무것도 저장하지 않는다"
assert cl.post(f"/wherewe/secretary/{got['runId']}/apply", json={"accept": []}).status_code == 400

# ---------- 진짜 흐름 (모델은 가짜): 읽고, 거절당하고, 제안하고, 고른 것만 저장 ----------
cl, llm = real(calls(("list_meetings", {}), ("get_meeting", {"meeting": str(shop)}), ("get_meeting", {"meeting": str(done)})),
               calls(("edit_todo", {"meeting": str(done), "todo": "t1", "owner": "준호"}), ("edit_todo", {"meeting": str(shop), "todo": "t2", "owner": "은비"}),
                     ("add_todo", {"meeting": str(shop), "text": "화분 사기", "owner": "준호", "due": SOON}),
                     ("create_meeting", {"title": "담당 정하기", "date": SOON, "agendas": ["모임 장소 예약"], "series": "모임"})),
               {"final": "제안했어요"})
got = go(cl, "포스터는 은비, 화분 사기 추가, 담당 정하기 회의")
assert got["status"] == "done" and got["stop"] == "finished" and got["final"] == "제안했어요" and got["llmCalls"] == 3, got
assert [(c["id"], c["do"]) for c in got["changes"]] == [("c1", "edit_todo"), ("c2", "add_todo"), ("c3", "create_meeting")]
assert len(got["steps"]) == 7 and "확정" in got["steps"][3]["error"] and got["meetings"][str(shop)]["title"] == "가게 2차", got["steps"]
assert store.get_minutes(conn, shop)["version"] == 1
res = apply(cl, got, "c1", "c2")
assert {k: v["result"] for k, v in res.items()} == {"c1": "saved", "c2": "saved"}
mn = store.get_minutes(conn, shop)
rows = mn["doc"][1]["items"]
assert mn["version"] == 2 and rows[1]["owner"] == "은비" and rows[0] == it("a", "간판 달기", isTodo=True, owner="준호", due="금요일", found=True), "한 번에 저장하고 다른 줄은 그대로"
assert {k: rows[2][k] for k in ("text", "owner", "due", "isTodo")} == {"text": "화분 사기", "owner": "준호", "due": SOON, "isTodo": True}
res = apply(cl, got, "c1", "c2", "c3")
new = res["c3"]["meetingId"]
assert store.get_minutes(conn, shop)["version"] == 2, "이미 저장한 것은 다시 저장하지 않는다"
m = store.get_meeting(conn, new)
assert m["planned"] and m["series"] == "모임" and m["meeting_date"].isoformat() == SOON and [a["title"] for a in m["agendas"]] == ["모임 장소 예약"], m
assert cl.get(f"/wherewe/secretary/{got['runId']}").json()["applied"]["c3"]["result"] == "saved"

# ---------- 승인 전에 다른 곳에서 바뀐 것은 덮어쓰지 않는다 ----------
cl, _ = real(calls(("get_meeting", {"meeting": str(shop)}), ("get_meeting", {"meeting": str(club)})),
             calls(("edit_todo", {"meeting": str(shop), "todo": "t1", "owner": "은비"}), ("edit_todo", {"meeting": str(shop), "todo": "t2", "due": SOON}),
                   ("edit_todo", {"meeting": str(club), "todo": "t1", "due": SOON}), ("add_agenda", {"meeting": str(new), "title": "회비"}),
                   ("create_meeting", {"title": "가게 3차", "date": SOON, "agendas": ["간판"], "series": "가게"})), {"final": "제안"})
got = go(cl, "은비")
doc = store.get_minutes(conn, shop)["doc"]
doc[1]["items"][0]["owner"] = "민지"
store.save_minutes(conn, shop, doc, "draft", "기본 양식", 2)                                        # 사람이 화면에서 담당을 바꿈
store.save_minutes(conn, club, store.get_minutes(conn, club)["doc"], "confirmed", "기본 양식", 1)    # 다른 회의록은 확정함
store.create_meeting(conn, "가게 3차", "가게", SOON)                                                  # 같은 날 회의가 생김
r = cl.put(f"/wherewe/meetings/{new}/plan", json={"title": "모임 2차", "series": "모임", "agendas": m["agendas"]})
assert r.status_code == 200 and r.json()["planned"] and r.json()["title"] == "모임 2차"
res = apply(cl, got, "c1", "c2", "c3", "c4", "c5")
assert {k: v["result"] for k, v in res.items()} == {"c1": "changed", "c2": "saved", "c3": "confirmed", "c4": "saved", "c5": "exists"}, res
rows = store.get_minutes(conn, shop)["doc"][1]["items"]
assert rows[0]["owner"] == "민지" and rows[1]["due"] == SOON, "바뀐 줄은 두고, 안 바뀐 줄은 저장한다"

# ---------- 미리 만든 회의를 시작하면 더는 안건을 넣지 않는다 ----------
assert [a["title"] for a in store.get_meeting(conn, new)["agendas"]] == ["모임 장소 예약", "회비"]
cl, _ = real(calls(("add_agenda", {"meeting": str(new), "title": "간식"})), {"final": "제안"})
got = go(cl)
body = {"title": "모임 2차", "agendas": m["agendas"], "start": True}
assert cl.put(f"/wherewe/meetings/{new}/plan", json=body).json()["planned"] is False and cl.put(f"/wherewe/meetings/{new}/plan", json=body).status_code == 409
assert apply(cl, got, "c1")["c1"]["result"] == "started"

# ---------- 한 번에 하나, 두 번 눌러도 회의는 하나, 모델 오류 ----------
rid = store.start_secretary(conn, "가")
assert rid and store.start_secretary(conn, "나") is None and cl.post("/wherewe/secretary/run", json={"request": "다"}).status_code == 409
conn.execute("UPDATE wherewe_agent_runs SET started_at = now() - interval '1 hour' WHERE id = %s", (rid,))
assert store.secretary_run(conn, rid)["status"] == "failed", "오래 멈춘 실행은 실패로 본다"
cl, _ = real(calls(("create_meeting", {"title": "한 번만", "date": SOON, "agendas": ["가"]})), {"final": "제안"})
got = go(cl)
ts = [threading.Thread(target=apply, args=(cl, got, "c1")) for _ in range(4)]
[t.start() for t in ts], [t.join() for t in ts]
assert sum(x["title"] == "한 번만" for x in store.list_meetings(conn)) == 1
cl, _ = real(TimeoutError(), TimeoutError())
got = go(cl)
assert got["status"] == "failed" and cl.post(f"/wherewe/secretary/{got['runId']}/apply", json={"accept": ["c1"]}).status_code == 404

# ---------- 지난 일 조사: 결과가 있으면 다시 하지 않는다 (조사 자체는 가짜) ----------
ask = calls(("open_items", {"series": "가게"}))
cl, llm = real(ask, {"final": "끝"}, ask, {"final": "끝"})
go(cl), go(cl)
assert conn.execute("SELECT count(*) FROM wherewe_agent_runs WHERE kind = 'prep_all' OR kind = 'prep_fixed'").fetchone()[0] == 1
assert '"status": "처음 확인"' in llm.seen[1] and "포스터 붙이기" in llm.seen[1]

# 기본값인 고정 순서: 고르고 → 읽고 → 한 번에. 제안만 남고 승인 전에는 저장되지 않는다
assert RealAI(llm=LLM(), timeout_s=5, search=lambda *a: [], real_ask=False).secretary_mode == "fixed"
cl, llm = real({"meetings": [str(shop)], "open_items": []}, {"actions": [{"tool": "edit_todo", "args": {"meeting": str(shop), "todo": "t1", "due": SOON}}], "final": "기한을 넣자고 제안했어요"}, mode="fixed")
got = go(cl, "간판 다는 기한을 사흘 뒤로 해 줘")
assert got["status"] == "done" and got["llmCalls"] == 2 and got["final"] == "기한을 넣자고 제안했어요", got
assert [c["do"] for c in got["changes"]] == ["edit_todo"] and [x["tool"] for x in got["steps"]] == ["search", "list_meetings", "get_meeting", "edit_todo"] and not got["applied"], got

pool.close()
conn.close()
print("ok: 회의 비서 서버 (제안·승인 저장·그사이 바뀜·확정·같은 날·시작·한 번만·모델 오류·조사 다시 쓰기)")
