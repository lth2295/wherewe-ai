"""DB·서버 뼈대 시험. 실제 Postgres 가 필요하다 (LLM 은 안 쓴다).
준비: 시험용 DB 를 하나 만들고 WHEREWE_TEST_DATABASE_URL (없으면 RAG_TEST_DATABASE_URL) 에 주소를 둔다. DB 이름은 test 로 끝나야 한다.
실행: python wherewe/tests/test_api_db.py        (표는 시험마다 비운다. 개발 DB 는 건드리지 않는다)
"""
import pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from wherewe.db.db import database_url, connect


def _guard():
    """시험 DB 가 없으면 건너뛰고, 개발 DB 로 보이면 멈춘다. 스크립트로 돌릴 때와 pytest 로 돌릴 때 모두 안전하게."""
    def stop(msg, code):
        if __name__ == "__main__":
            print(msg)
            sys.exit(code)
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
        stop(f"중단: 시험 DB 이름은 test 로 끝나야 함 (지금 {name!r}). 개발 DB 를 지울 수 있어서 멈춤", 2)
    return url


URL = _guard()

from fastapi import FastAPI
from fastapi.testclient import TestClient
from psycopg import OperationalError

from wherewe.db.migrate import migrate
from wherewe.db.db import make_pool
from wherewe.api.routes import make_router
from wherewe.agents.tools import FORBIDDEN_IN_ALERT, TOOL_NAMES

with connect(URL) as c:
    migrate(c)
    again = migrate(c)
    assert again == [], f"두 번째 마이그레이션은 아무것도 적용하지 않아야 함: {again}"
    c.execute("TRUNCATE wherewe_meetings, wherewe_agent_runs, wherewe_answers RESTART IDENTITY CASCADE")

pool = make_pool(URL, max_size=3)
app = FastAPI()
app.include_router(make_router(pool))
cl = TestClient(app)


def new_meeting(title="시험 회의", **extra):
    r = cl.post("/wherewe/meetings", json={"title": title, **extra})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def add_lines(mid, n=3):
    r = cl.post(f"/wherewe/meetings/{mid}/utterances",
                json={"lines": [{"seq": i, "text": f"발언 {i}", "speaker": "A", "startMs": i * 1000, "endMs": i * 1000 + 900} for i in range(1, n + 1)]})
    assert r.status_code == 200, r.text
    return r.json()


# ---- 회의·발언 ----
r = cl.post("/wherewe/meetings", json={"title": "  "})
assert r.status_code == 400 and r.json()["error"] == "INVALID_INPUT"
assert cl.post("/wherewe/meetings", json={"title": "x", "meetingDate": "11월 10일"}).status_code == 400
assert cl.post("/wherewe/meetings", json=[1]).status_code == 400, "객체가 아닌 본문은 400"
mid = new_meeting("킥오프", series="A", meetingDate="2026-11-10")
m = cl.get(f"/wherewe/meetings/{mid}").json()
assert m["title"] == "킥오프" and m["series"] == "A" and m["meeting_date"] == "2026-11-10" and m["status"] == "new" and m["boards"] == {}
assert cl.get("/wherewe/meetings/999").status_code == 404
assert cl.get("/wherewe/meetings/abc").status_code == 400 and cl.get("/wherewe/meetings/0").status_code == 400
assert len(cl.get("/wherewe/meetings").json()["meetings"]) == 1

assert add_lines(mid, 3) == {"received": 3, "added": 3}
assert add_lines(mid, 3)["added"] == 0, "같은 줄 번호를 다시 보내면 무시"
assert cl.post(f"/wherewe/meetings/{mid}/utterances", json={"lines": [{"seq": 0, "text": "x"}]}).status_code == 400
assert cl.post(f"/wherewe/meetings/{mid}/utterances", json={"lines": []}).status_code == 400
assert cl.post("/wherewe/meetings/999/utterances", json={"lines": [{"seq": 1, "text": "x"}]}).status_code == 404

# ---- 진행자·안건·발언 읽기 ----
assert m["host"] is None and m["agendas"] == [], "안 주면 진행자 없음, 안건 빈 목록"
mid2 = new_meeting("주간", host="민지", agendas=[{"id": "a1", "title": "예산"}, {"id": "a2", "title": "일정"}])
m2 = cl.get(f"/wherewe/meetings/{mid2}").json()
assert m2["host"] == "민지" and m2["agendas"] == [{"id": "a1", "title": "예산"}, {"id": "a2", "title": "일정"}]
assert cl.post("/wherewe/meetings", json={"title": "x", "agendas": [{"id": "a1"}]}).status_code == 400, "안건 제목 없으면 400"
assert cl.post("/wherewe/meetings", json={"title": "x", "agendas": "예산"}).status_code == 400
u = cl.get(f"/wherewe/meetings/{mid}/utterances").json()
assert [x["seq"] for x in u["utterances"]] == [1, 2, 3] and u["more"] is False and u["utterances"][0]["startMs"] == 1000
assert [x["seq"] for x in cl.get(f"/wherewe/meetings/{mid}/utterances?after=2").json()["utterances"]] == [3]
assert cl.get("/wherewe/meetings/999/utterances").status_code == 404
assert cl.get(f"/wherewe/meetings/{mid}/utterances?after=-1").status_code == 400

# ---- 회의록 저장 ----
mn = f"/wherewe/meetings/{mid2}/minutes"
doc = [{"title": "결정 사항", "items": [{"id": "d1", "text": "예산 100만원", "cites": [2], "label": None, "extra": "버림"}]},
       {"title": "할 일", "items": [{"id": "t1", "text": "", "cites": [], "manual": True, "owner": "민지", "due": None, "isTodo": True}]}]
assert cl.get(mn).status_code == 404, "저장 전에는 404"
r = cl.put(mn, json={"doc": doc, "status": "draft", "templateName": "기본", "baseVersion": None})
assert r.status_code == 200, r.text
saved = r.json()
assert saved["version"] == 1 and saved["status"] == "draft" and saved["templateName"] == "기본" and saved["confirmedAt"] is None
assert "extra" not in saved["doc"][0]["items"][0], "모르는 칸은 버린다"
assert saved["doc"][1]["items"][0] == {"id": "t1", "text": "", "cites": [], "manual": True, "owner": "민지", "due": None, "isTodo": True}
assert cl.get(mn).json()["doc"] == saved["doc"]
lst = {x["id"]: x for x in cl.get("/wherewe/meetings").json()["meetings"]}
assert lst[mid2]["minutes_status"] == "draft" and lst[mid2]["minutes_version"] == 1 and lst[mid]["minutes_status"] is None

doc[0]["items"][0]["text"] = "예산 120만원"
r = cl.put(mn, json={"doc": doc, "status": "draft", "baseVersion": 1})
assert r.status_code == 200 and r.json()["version"] == 2
r = cl.put(mn, json={"doc": doc, "status": "draft", "baseVersion": 1})
assert r.status_code == 409 and r.json()["error"] == "VERSION_CONFLICT" and r.json()["current"]["version"] == 2, "옛 version 으로 저장하면 거절"
r = cl.put(mn, json={"doc": doc, "status": "draft", "baseVersion": None})
assert r.status_code == 409 and r.json()["error"] == "VERSION_CONFLICT", "이미 있는데 처음 저장처럼 보내면 거절"
assert cl.put(f"/wherewe/meetings/{mid}/minutes", json={"doc": doc, "status": "draft", "baseVersion": 3}).json()["error"] == "VERSION_CONFLICT"
for bad in ({"doc": doc, "status": "done", "baseVersion": 2}, {"doc": doc, "status": "draft"},
            {"doc": "x", "status": "draft", "baseVersion": 2}, {"doc": [{"title": "t", "items": [{"id": "i", "cites": ["3"]}]}], "status": "draft", "baseVersion": 2},
            {"doc": [{"title": "t", "items": [{"text": "id 없음"}]}], "status": "draft", "baseVersion": 2},
            {"doc": [{"title": "t", "items": [{"id": "i", "manual": "yes"}]}], "status": "draft", "baseVersion": 2}):
    assert cl.put(mn, json=bad).status_code == 400, bad
assert cl.put("/wherewe/meetings/999/minutes", json={"doc": [], "status": "draft", "baseVersion": None}).status_code == 404

r = cl.put(mn, json={"doc": doc, "status": "confirmed", "templateName": "기본", "baseVersion": 2})
assert r.status_code == 200 and r.json()["status"] == "confirmed" and r.json()["version"] == 3 and r.json()["confirmedAt"]
r = cl.put(mn, json={"doc": doc, "status": "draft", "baseVersion": 3})
assert r.status_code == 409 and r.json()["error"] == "MINUTES_CONFIRMED" and r.json()["current"]["status"] == "confirmed", "확정 뒤에는 못 고침"

# ---- 팀 AI 서버가 PUT 하는 결과 ----
live = f"/internal/meetings/{mid}/live-summary"
assert cl.put(live, json={"version": 5, "summary": ["a"]}).json() == {"accepted": True, "result": "stored"}
assert cl.put(live, json={"version": 4, "summary": ["옛것"]}).json()["result"] == "stale", "낮은 version 은 버린다"
assert cl.put(live, json={"version": 5, "summary": ["b"]}).json()["result"] == "stored", "같은 version 은 덮어쓴다 (재전송)"
assert cl.put(live, json={"summary": []}).status_code == 400, "version 없으면 400"
assert cl.put(live, json={"version": "5"}).status_code == 400, "version 이 글자면 400"
assert cl.put("/internal/meetings/999/live-summary", json={"version": 1}).status_code == 404
assert cl.put("/internal/meetings/x/live-summary", json={"version": 1}).status_code == 400

cls = f"/internal/meetings/{mid}/agenda-classification"
cl.put(cls, json={"version": 1, "final": False, "lines": [{"seq": 1, "agendaId": 1}, {"seq": 2, "agendaId": 1}]})
cl.put(cls, json={"version": 2, "final": False, "lines": [{"seq": 2, "agendaId": 2}, {"seq": 3, "agendaId": 2}]})
assert cl.put(cls, json={"version": 1, "lines": [{"seq": 9, "agendaId": 9}]}).json()["result"] == "stale"
with connect(URL) as c:
    row = c.execute("SELECT version, payload FROM wherewe_boards WHERE meeting_id=%s AND kind='agenda_classification'", (mid,)).fetchone()
merged = {x["seq"]: x["agendaId"] for x in row[1]["lines"]}
assert row[0] == 2 and merged == {1: 1, 2: 2, 3: 2}, f"줄 번호별로 합치고 같은 줄은 새 값이 이긴다: {merged}"

assert cl.get(f"/wherewe/meetings/{mid}/board").status_code == 404, "보드를 받기 전에는 404"
board = {"version": 7, "agendas": [{"agendaId": 1}], "todaySummary": None}
assert cl.put(f"/internal/meetings/{mid}/agenda-board", json=board).json()["result"] == "stored"
got = cl.get(f"/wherewe/meetings/{mid}/board").json()
assert got["version"] == 7 and got["board"]["agendas"] == [{"agendaId": 1}]
assert cl.get(f"/wherewe/meetings/{mid}").json()["boards"] == {"live_summary": 5, "agenda_classification": 2, "agenda_board": 7}

# ---- ① (가짜) ----
empty = new_meeting("줄 없는 회의")
r = cl.post(f"/wherewe/meetings/{empty}/assistant/run")
assert r.status_code == 409 and r.json()["error"] == "NO_UTTERANCES", "줄이 없으면 근거를 못 대므로 막는다"
r = cl.post(f"/wherewe/meetings/{mid}/assistant/run", json={"mode": "agent"})
assert r.status_code == 200, r.text
run_a = r.json()["runId"]
assert cl.post(f"/wherewe/meetings/{mid}/assistant/run", json={"mode": "x"}).status_code == 400
alerts = cl.get(f"/wherewe/meetings/{mid}/alerts").json()
assert len(alerts["alerts"]) == 1 and len(alerts["rechecks"]) == 1
a = alerts["alerts"][0]
assert set(a["evidenceSeqs"]) <= {1, 2, 3} and a["evidenceSeqs"], "근거 줄은 실제 있는 줄이어야 함"
assert a["reason"].strip() and not FORBIDDEN_IN_ALERT.search(a["text"]), "알림은 이유가 있고 확정·공유 표현이 없어야 함"
run = cl.get(f"/wherewe/runs/{run_a}").json()
assert run["kind"] == "assistant_agent" and run["status"] == "done" and run["stop_reason"] == "fake" and run["model"] == "fake"
assert [t["step"] for t in run["toolCalls"]] == [1, 2, 3, 4] and run["tool_calls"] == 4
assert {t["tool"] for t in run["toolCalls"]} <= set(TOOL_NAMES), "기록되는 도구 이름은 실제 도구 9개 안에 있어야 함"
run_f = cl.post(f"/wherewe/meetings/{mid}/assistant/run").json()["runId"]
assert cl.get(f"/wherewe/runs/{run_f}").json()["kind"] == "assistant_fixed", "mode 를 안 주면 고정 순서"
assert len(cl.get(f"/wherewe/meetings/{mid}/alerts").json()["rechecks"]) == 1, "같은 항목의 보류는 한 번만"
assert cl.get("/wherewe/runs/999").status_code == 404
# [도움 안 됨]: 누른 사실만, 같은 viewer 는 한 번, 다른 회의의 알림·잘못된 값은 거절 (0010)
aid = a["id"]
assert a["notHelpful"] == 0
nh = lambda body, m=mid, x=aid: cl.post(f"/wherewe/meetings/{m}/alerts/{x}/not-helpful", json=body)
assert nh({"role": "guest", "viewer": "v1"}).json() == {"alertId": aid, "notHelpful": 1}
assert nh({"role": "guest", "viewer": "v1"}).json()["notHelpful"] == 1, "같은 사람이 다시 눌러도 한 번"
assert nh({"role": "host", "viewer": "v2"}).json()["notHelpful"] == 2
assert cl.get(f"/wherewe/meetings/{mid}/alerts").json()["alerts"][0]["notHelpful"] == 2
assert nh({"role": "boss", "viewer": "v3"}).status_code == 400 and nh({"role": "host"}).status_code == 400
assert nh({"role": "host", "viewer": "v3"}, m=empty).status_code == 404, "다른 회의의 알림"
assert nh({"role": "host", "viewer": "v3"}, x=999999).status_code == 404
dec = cl.get(f"/wherewe/meetings/{mid}/assistant-decisions").json()["decisions"]
assert [d["decision"] for d in dec] == ["알림", "보류", "안 함"] * 2 and all(d["reason"] and d["runId"] for d in dec), dec
assert dec[2]["itemType"] == "other" and dec[2]["atSeq"] == 3, "가짜 판단도 진짜와 같은 모양 ('안 함'도 이유와 함께)"
assert cl.get(f"/wherewe/meetings/{empty}/assistant-decisions").json() == {"decisions": []}
assert cl.get("/wherewe/meetings/999/assistant-decisions").status_code == 404
rl = cl.get(f"/wherewe/meetings/{mid}/runs").json()["runs"]
assert [r["id"] for r in rl] == [run_a, run_f] and rl[0]["kind"] == "assistant_agent" and rl[0]["toolCalls"] == 4, rl
assert cl.get("/wherewe/meetings/999/runs").status_code == 404

# ---- ② (가짜) ----
assert cl.get(f"/wherewe/meetings/{mid}/review-items").json() == {"items": []}
r1 = cl.post(f"/wherewe/meetings/{mid}/review/run").json()
items = cl.get(f"/wherewe/meetings/{mid}/review-items").json()["items"]
assert len(items) == 1 and items[0]["runId"] == r1["runId"] and items[0]["evidenceSeqs"] == [3]
r2 = cl.post(f"/wherewe/meetings/{mid}/review/run").json()
items = cl.get(f"/wherewe/meetings/{mid}/review-items").json()["items"]
assert len(items) == 1 and items[0]["runId"] == r2["runId"], "확인 목록은 덮어쓴다 (쌓이지 않음)"
it = items[0]["id"]
assert items[0]["checked"] is False and items[0]["resolution"] is None
r = cl.put(f"/wherewe/meetings/{mid}/review-items/{it}", json={"checked": True, "resolution": "바뀐 결정이에요"})
assert r.status_code == 200 and r.json()["checked"] is True and r.json()["resolution"] == "바뀐 결정이에요", r.text
assert cl.get(f"/wherewe/meetings/{mid}/review-items").json()["items"][0]["checked"] is True, "확인 표시는 남는다"
r = cl.put(f"/wherewe/meetings/{mid}/review-items/{it}", json={"checked": False, "resolution": "고칠게요"})
assert r.json()["checked"] is False and r.json()["resolution"] is None, "끄면 고른 버튼도 지운다"
assert cl.put(f"/wherewe/meetings/{mid}/review-items/{it}", json={"checked": "yes"}).status_code == 400
assert cl.put(f"/wherewe/meetings/{mid}/review-items/{it}", json={"checked": True, "resolution": "가" * 41}).status_code == 400
assert cl.put(f"/wherewe/meetings/{mid}/review-items/99999", json={"checked": True}).status_code == 404
assert cl.put(f"/wherewe/meetings/{empty}/review-items/{it}", json={"checked": True}).status_code == 404, "다른 회의의 항목은 못 고친다"
r3 = cl.post(f"/wherewe/meetings/{empty}/review/run")
assert r3.status_code == 200 and cl.get(f"/wherewe/meetings/{empty}/review-items").json()["items"][0]["evidenceSeqs"] == []

# ---- 세 칸 답변 (가짜) ----
assert cl.post("/wherewe/ask", json={"question": ""}).status_code == 400
assert cl.post("/wherewe/ask", json={"question": "q", "meetingId": 999}).status_code == 404
nf = cl.post("/wherewe/ask", json={"question": "예산 상한이 얼마였죠?"}).json()
assert nf["status"] == "not_found"
ans = cl.get(f"/wherewe/answers/{nf['answerId']}").json()
assert ans["meeting"] is None and ans["past"] is None and ans["general"] is None, "나오지 않았어요 → 세 칸 모두 비어 있음"
ok = cl.post("/wherewe/ask", json={"question": "정원 기본값이 뭐였죠?", "meetingId": mid}).json()
ans = cl.get(f"/wherewe/answers/{ok['answerId']}").json()
assert ans["status"] == "answered" and ans["meeting"]["cites"] == [3] and ans["past"] is None
assert ans["general"]["mark"] == "회의 내용이 아니라 일반 설명이에요"
assert cl.get("/wherewe/answers/999").status_code == 404
assert cl.get(f"/wherewe/runs/{ok['runId']}").json()["kind"] == "answer"
# 화면 세 상태를 띄우는 시험용 표시 (B5-2·3·4)
run = cl.get(f"/wherewe/runs/{ok['runId']}").json()
assert [t["tool"] for t in run["toolCalls"]] == ["get_board", "get_utterances"] and run["toolCalls"][1]["result"]["pastDocs"] == 0
bad = cl.post("/wherewe/ask", json={"question": "[시험:실패] 정원?", "meetingId": mid}).json()
assert bad["status"] == "failed" and cl.get(f"/wherewe/runs/{bad['runId']}").json()["status"] == "failed"
nope = cl.post("/wherewe/ask", json={"question": "[시험:없음] 정원?", "meetingId": mid}).json()
assert nope["status"] == "not_found"
import time as _t
t0 = _t.monotonic(); slow = cl.post("/wherewe/ask", json={"question": "[시험:느림] 정원?", "meetingId": mid}).json()
assert slow["status"] == "answered" and _t.monotonic() - t0 >= 2.9, "느림: 단계마다 1.5초"

# ---- DB 가 없을 때 ----
class DownPool:
    def connection(self):
        raise OperationalError("연결 안 됨")

app2 = FastAPI()
app2.include_router(make_router(DownPool()))
r = TestClient(app2).get("/wherewe/meetings")
assert r.status_code == 503 and r.json()["error"] == "NOT_READY", "DB 가 꺼져 있으면 503"

# ---- 회의를 지우면 딸린 것도 같이 지워진다 ----
with connect(URL) as c:
    c.execute("DELETE FROM wherewe_meetings WHERE id = %s", (mid2,))
    assert c.execute("SELECT count(*) FROM wherewe_minutes WHERE meeting_id = %s", (mid2,)).fetchone()[0] == 0
    c.execute("DELETE FROM wherewe_meetings WHERE id = %s", (mid,))
    for t in ("wherewe_utterances", "wherewe_boards", "wherewe_alerts", "wherewe_rechecks", "wherewe_review_items", "wherewe_agent_runs"):
        n = c.execute(f"SELECT count(*) FROM {t} WHERE meeting_id = %s", (mid,)).fetchone()[0]
        assert n == 0, f"{t} 에 남아 있음"
    assert c.execute("SELECT count(*) FROM wherewe_alert_feedback WHERE alert_id = %s", (aid,)).fetchone()[0] == 0, "알림과 같이 지워짐"

pool.close()
print("OK  test_api_db")
