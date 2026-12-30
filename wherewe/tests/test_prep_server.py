"""서버의 회의 준비 조사 (API · 실행 기록 · 색인에서 항목 모으기) 시험. 실제 Postgres 가 필요하다. 임베딩·모델은 가짜 (0원).
회의록 문서 번호 992001~ 만 쓴다. 실행: python wherewe/tests/test_prep_server.py   (준비는 test_meeting_rag_server.py 와 같다)
"""
import hashlib, json, math, pathlib, re, sys, time
from datetime import date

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
from wherewe.meeting_rag import links, rewrite
from wherewe.meeting_rag.serve import MeetingRagSearch
from wherewe.team_api import Reply

WS, DOC0, SERIES = 1, 992001, "준비 조사 시험 모임"
conn = connect(URL)
migrate(conn)
conn.execute("TRUNCATE wherewe_meetings, wherewe_agent_runs, wherewe_answers RESTART IDENTITY CASCADE")
conn.execute("DELETE FROM wherewe_rag_units WHERE workspace_id = %s", (WS,))
conn.execute("DELETE FROM rag_documents WHERE source_type = 'minutes' AND doc_id BETWEEN %s AND %s", (DOC0, DOC0 + 99))


class FakeEmb:
    model_id = "fake-emb@0"

    def _v(self, text):
        v = [0.0] * 384
        for w in re.findall(r"[0-9A-Za-z가-힣]+", text):
            for g in ([w] if len(w) == 1 else [w[i:i + 2] for i in range(len(w) - 1)]):
                v[int(hashlib.md5(g.encode()).hexdigest(), 16) % 384] += 1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def embed_passages(self, texts):
        return [self._v(t) for t in texts]

    def embed_query(self, text):
        return self._v(text)


def add(n, day, sections, lines):
    doc = DOC0 + n
    conn.execute("INSERT INTO rag_documents (doc_id, doc_version, workspace_id, source_type, title, status, chunk_count, meeting_started_at) "
                 "VALUES (%s,'v1',%s,'minutes',%s,'ready',0,%s)", (doc, WS, f"{n}차 회의록", f"{day} 09:00:00"))
    zero, i = "[" + ",".join(["0"] * 384) + "]", 0
    for heading, rows in sections:
        for ln in rows:
            conn.execute("INSERT INTO rag_chunks (source_type, doc_id, doc_version, workspace_id, chunk_index, content, location, token_count, embedding) "
                         "VALUES ('minutes',%s,'v1',%s,%s,%s,%s,1,%s::vector)", (doc, WS, i, ln, json.dumps({"type": "section", "heading": heading, "label": heading}), zero))
            i += 1
    m = store.create_meeting(conn, f"{n}차 회의", SERIES, day)
    store.add_utterances(conn, m["id"], [{"seq": j, "text": t, "speaker": s, "startMs": None, "endMs": None} for j, (s, t) in enumerate(lines, 1)])
    store.set_minutes_doc(conn, m["id"], doc)
    return m["id"]


m1 = add(1, date(2027, 2, 1), [("회의 개요", ["주제: 개업 준비"]), ("할 일", ["사은품 주문하기 (준호, 2027-02-05)", "간판 업체 알아보기 (미정, 미정)", "전단지 돌리기 (민지, 2027-02-03)"])], [
    ("민지", "개업 준비 할 일을 나눠요"), ("준호", "사은품은 제가 주문할게요"), ("민지", "간판 업체는 누가 알아볼지 다음에 정해요"),
    ("준호", "주차장은 어떻게 할까요"), ("민지", "주차장 빌리는 건 더 알아보고 다음에 정해요")])
m2 = add(2, date(2027, 2, 8), [("회의 개요", ["주제: 개업 점검"]), ("할 일", ["풍선 사기 (민지, 2027-02-12)"]), ("미완료 안건", ["간판 업체 알아보기: 이어서 진행 중"])], [
    ("준호", "사은품은 80개 주문 넣었어요"), ("민지", "간판 업체는 아직 못 알아봤어요"), ("민지", "풍선은 제가 살게요")])


def answers(system, user):
    if system == links.READ_SYSTEM:
        return {"reasons": [], "topics": [{"title": "주차장 빌리기", "summary": "더 알아보고 다음에 정하기로 했다.", "utterances": ["u4", "u5"]}]} if "주차장" in user else {}
    if system == links.REPORT_SYSTEM:
        t = {m[2]: m[1] for m in re.finditer(r"^(t\d+): (\S+)", user, re.M)}
        return {"links": [{"todo": t["사은품"], "utterances": ["u1"], "status": "done"}, {"todo": t["간판"], "utterances": ["u2"], "status": "ongoing"}]} if "80개" in user else {}
    if system in (links.SUPERSEDE_SYSTEM, links.ALIAS_SYSTEM, rewrite.READ_SYSTEM):
        return {}
    if "[항목]" in user:                                      # 한 번에: 풍선만 마지막 회의 발언으로 끝남, 나머지는 말 없음
        n = re.findall(r"^(\d+)번 회의 \d{4}", user, re.M)[-1]
        return {"items": [{"id": i, "status": "끝남", "evidence": [[int(n), 1]]} if "풍선" in t else {"id": i, "status": "말 없음", "evidence": []}
                          for i, t in re.findall(r"^(i\d+)\. (.+)$", user, re.M)]}
    if "[도구]" in system:                                    # 에이전트: 단서가 있으면 바로, 없으면 두 번 찾고 말 없음
        hint = re.search(r"- (\d+)번 회의 (\d+)줄 \((.+?)일 수 있음\)", user)
        if hint:
            return {"tool": "conclude", "args": {"status": "끝남" if "끝났다는" in hint[3] else "안 끝남", "evidence": [[int(hint[1]), int(hint[2])]], "reason": "", "agenda": ""}}
        n = user.count("[도구 search_meetings")
        return {"tool": "search_meetings", "args": {"query": ["주차장", "주차 자리"][n]}} if n < 2 else {"tool": "conclude", "args": {"status": "말 없음", "evidence": []}}
    return {"status": "안 끝남", "evidence": [[2, 2]], "reason": "", "agenda": ""}


class LLM:
    name = model = "fake-llm"

    def generate(self, system, user, timeout_s):
        return Reply(json.dumps(answers(system, user), ensure_ascii=False), input_tokens=100, output_tokens=10)


pool = make_pool(URL, max_size=4)


def client(ai=None):
    app = FastAPI()
    app.include_router(make_router(pool, ai=ai))
    return TestClient(app)


def wait(cl, series=SERIES):
    for _ in range(100):
        r = cl.get("/wherewe/prep", params={"series": series}).json()
        if r["status"] != "running":
            return r
        time.sleep(0.05)
    raise AssertionError("조사가 끝나지 않음")


# ---------- 가짜 AI: 모양과 형식 오류 ----------
cl = client()
assert cl.get("/wherewe/prep", params={"series": SERIES}).json() == {"status": "none", "runId": None}
assert cl.get("/wherewe/prep").status_code == 400 and cl.post("/wherewe/prep/run", json={"series": " "}).status_code == 400
r = cl.post("/wherewe/prep/run", json={"series": SERIES})
assert r.status_code == 202 and r.json()["started"], r.text
got = wait(cl)
assert got["status"] == "done" and got["mode"] == "fixed" and [m["id"] for m in got["meetings"]] == [m1, m2] and got["stale"] is False, got

# ---------- 진짜 흐름 (에이전트, 모델·임베딩은 가짜) ----------
rag = MeetingRagSearch(url=URL, emb=FakeEmb(), llm=LLM(), timeout_s=5)
cl = client(RealAI(llm=LLM(), timeout_s=5, search=lambda *a: [], real_ask=False, real_prep=True, prep_mode="agent", prep_rag=rag))
run_id = cl.post("/wherewe/prep/run", json={"series": SERIES}).json()["runId"]
got = wait(cl)
assert got["status"] == "done" and got["mode"] == "agent" and got["runId"] == run_id, got
by = {i["text"].split(" — ")[0]: i for i in got["items"]}
assert {k: v["status"] for k, v in by.items()} == {"사은품 주문하기": "끝남", "간판 업체 알아보기": "안 끝남", "전단지 돌리기": "말 없음",
                                                   "주차장 빌리기": "말 없음", "풍선 사기": "처음 확인"}, by
assert by["사은품 주문하기"]["evidence"] == [{"meeting": 2, "seq": 1, "text": "준호: 사은품은 80개 주문 넣었어요"}]
assert by["간판 업체 알아보기"]["meeting"] == 1, "뒤 회의의 미완료 줄은 처음 것과 한 건"
assert [a["key"] for a in got["agendas"]][0] in (by["간판 업체 알아보기"]["key"], by["전단지 돌리기"]["key"]) and by["사은품 주문하기"]["key"] not in [a["key"] for a in got["agendas"]]
run = store.get_run(conn, run_id)
assert run["kind"] == "prep_agent" and run["meeting_id"] is None and run["status"] == "done" and run["llm_calls"] > 8, run
tools = [c["tool"] for c in run["toolCalls"]]
assert tools[0] == "list_items" and tools[-1] == "save_prep" and tools.count("conclude") == 4 and [c["step"] for c in run["toolCalls"]] == list(range(1, len(tools) + 1))

# ---------- 사람이 [끝남]으로 고른 할 일은 조사하지 않는다. 회의록이 더 생기면 stale ----------
store.create_meeting(conn, "3차 회의", SERIES, date(2027, 2, 15), carry_over={"meetingId": m1, "done": ["전단지 돌리기 (담당 민지, 기한 2027-02-03)"]})
cl.post("/wherewe/prep/run", json={"series": SERIES})
assert "전단지 돌리기" not in [i["text"] for i in wait(cl)["items"]]
m4 = store.create_meeting(conn, "4차 회의", SERIES, date(2027, 2, 22))["id"]
store.set_minutes_doc(conn, m4, DOC0 + 50)
assert cl.get("/wherewe/prep", params={"series": SERIES}).json()["stale"] is True

# ---------- 한 번에 묻기(기본): 아직 확정 안 한 마지막 회의의 발언도 본다. 확정돼 문서가 이어지면 stale ----------
m5 = store.create_meeting(conn, "5차 회의", SERIES, date(2027, 3, 1))["id"]
store.add_utterances(conn, m5, [{"seq": 1, "text": "민지: 풍선은 다 샀어요"}])
ai = RealAI(llm=LLM(), timeout_s=5, search=lambda *a: [], real_ask=False, real_prep=True, prep_rag=rag)
cl = client(ai)
cl.post("/wherewe/prep/run", json={"series": SERIES})
assert {i["text"]: i["status"] for i in wait(cl)["items"]}["풍선 사기"] == "처음 확인", "끝나지 않은 회의는 보지 않는다"
store.mark_ended(conn, m5)
assert cl.get("/wherewe/prep", params={"series": SERIES}).json()["stale"] is True
cl.post("/wherewe/prep/run", json={"series": SERIES})
got = wait(cl)
by = {i["text"]: i for i in got["items"]}
assert got["mode"] == "all" and by["풍선 사기"]["status"] == "끝남" and by["풍선 사기"]["evidence"][0]["text"] == "민지: 풍선은 다 샀어요", got
assert [m["id"] for m in got["meetings"]] == [m1, m2, m5] and got["meetings"][-1]["docId"] is None
import wherewe.api.real_ai as real_ai_mod
real_ai_mod.PREP_ALL_CHARS = 10                          # 발언이 너무 길면 고정 방식으로 (확정한 회의만)
cl.post("/wherewe/prep/run", json={"series": SERIES})
got = wait(cl)
assert got["mode"] == "fixed" and [m["id"] for m in got["meetings"]] == [m1, m2], got["mode"]
real_ai_mod.PREP_ALL_CHARS = 60_000

# ---------- 조사 중이면 새로 시작하지 않는다. 오래 멈춘 실행은 실패로 본다 ----------
a, fresh = store.start_prep(conn, "prep_fixed", "다른 모임")
b, again = store.start_prep(conn, "prep_fixed", "다른 모임")
assert a == b and fresh and not again
store.log_tool_call(conn, a, 1, "list_items", {}, {"look": 5})
store.log_tool_call(conn, a, 2, "conclude", {"item": "가"}, None, "보지 않은 줄")
store.log_tool_call(conn, a, 3, "conclude", {"item": "가"}, {"ok": True})
assert store.latest_prep(conn, "다른 모임")["progress"] == {"done": 1, "total": 5}
conn.execute("UPDATE wherewe_agent_runs SET started_at = now() - interval '1 hour' WHERE id = %s", (a,))
assert store.latest_prep(conn, "다른 모임")["status"] == "failed" and store.start_prep(conn, "prep_fixed", "다른 모임")[1]


# ---------- 색인이 실패하면 실행도 실패로 남는다 ----------
class Boom:
    def prepare(self, *a):
        raise TimeoutError("가짜")


cl = client(RealAI(llm=LLM(), timeout_s=5, search=lambda *a: [], real_ask=False, real_prep=True, prep_rag=Boom()))
cl.post("/wherewe/prep/run", json={"series": SERIES})
assert wait(cl)["status"] == "failed"

pool.close()
conn.execute("DELETE FROM rag_documents WHERE source_type = 'minutes' AND doc_id BETWEEN %s AND %s", (DOC0, DOC0 + 99))
conn.close()
print("ok: 회의 준비 조사 (API·실행 기록·항목 모으기·끝남 제외·다시 누름·실패)")
