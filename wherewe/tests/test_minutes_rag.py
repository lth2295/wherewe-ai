"""확정 회의록을 팀 RAG 에 넣기 시험 (wherewe/api/minutes_rag.py). 실제 Postgres 가 필요하다 (모델·임베딩은 안 쓴다).
실행: python wherewe/tests/test_minutes_rag.py   (시험 DB 주소는 test_api_db.py 와 같음. 표는 시험마다 비운다)
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from wherewe.db.db import database_url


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

from rag.errors import IngestError
from rag.loaders.minutes import load_minutes
from wherewe.api import store
from wherewe.api.minutes_rag import (
    CALLBACK_PATH,
    DOC_OFFSET,
    MinutesIndexer,
    team_minutes,
)
from wherewe.api.routes import make_router
from wherewe.db.db import connect, make_pool
from wherewe.db.migrate import migrate

with connect(URL) as c:
    migrate(c)
    c.execute("TRUNCATE wherewe_meetings, wherewe_agent_runs, wherewe_answers RESTART IDENTITY CASCADE")
    # 회의 번호를 1부터 다시 쓰므로, 예전에 넣은 WhereWe 회의록 문서(10억 + 회의 번호)도 지운다 (같은 번호로 착각하지 않게)
    c.execute("DELETE FROM rag_jobs WHERE source_type = 'minutes' AND doc_id > %s", (DOC_OFFSET,))
    c.execute("DELETE FROM rag_documents WHERE source_type = 'minutes' AND doc_id > %s", (DOC_OFFSET,))

pool = make_pool(URL, max_size=3)


class FakeSubmit:
    def __init__(self, fail=False, reply=None):
        self.calls, self.fail = [], fail
        self.reply = reply or {"enqueued": True, "ignored": False, "status": "queued"}

    def __call__(self, doc_id, version, workspace_id, title, minutes, callback_url):
        if self.fail:
            raise ConnectionError("RAG DB 꺼짐")
        self.calls.append({"docId": doc_id, "version": version, "ws": workspace_id, "title": title,
                           "minutes": minutes, "callback": callback_url})
        return self.reply


def client(on_confirm):
    app = FastAPI()
    app.include_router(make_router(pool, on_confirm=on_confirm))
    return TestClient(app)


DOC = [{"title": "1. 회의 개요", "items": [{"id": "o", "text": "축제 준비를\n논의함", "cites": [1]}]},
       {"title": "2. 결정 사항", "items": [{"id": "d", "text": "장소는 광장", "cites": [2]}]},
       {"title": "3. 할 일", "items": [{"id": "t1", "text": "현수막 주문", "cites": [3], "isTodo": True, "owner": "지수", "due": "수요일"},
                                    {"id": "t2", "text": "자원봉사자 모집", "cites": [], "manual": True},
                                    {"id": "t3", "text": " ", "cites": [], "manual": True}]},
       {"title": "4. 미완료 안건", "items": []},
       {"title": "5. 이야기 중 나온 안건", "items": [{"id": "x", "label": "다음 회의 일정", "text": "금요일 3시", "cites": [4]}]}]


def new(cl, title, series="F", date="2026-12-01"):
    r = cl.post("/wherewe/meetings", json={"title": title, "series": series, "meetingDate": date})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def confirm(cl, mid, doc=DOC):
    assert cl.put(f"/wherewe/meetings/{mid}/minutes", json={"doc": doc, "status": "draft", "baseVersion": None}).status_code == 200
    r = cl.put(f"/wherewe/meetings/{mid}/minutes", json={"doc": doc, "status": "confirmed", "baseVersion": 1})
    assert r.status_code == 200, r.text
    return r.json()


# ---- 1) 팀 형식으로 바꾸기: 팀 검사를 통과하고, 팀 RAG 가 넣는 줄이 기대와 같다 ----
fake = FakeSubmit()
cl = client(MinutesIndexer("http://127.0.0.1:8000/", submit=fake))
m1 = new(cl, "F-1")
with pool.connection() as conn:
    store.save_minutes(conn, m1, DOC, "draft", None, None)
    tm = team_minutes(store.get_meeting(conn, m1), store.get_minutes(conn, m1))
assert tm["formatVersion"] == "1.0" and tm["meetingId"] == m1 and tm["meetingStartAt"] == "2026-12-01"
assert [s["title"] for s in tm["sections"]] == ["회의 개요", "결정 사항", "할 일", "미완료 안건", "이야기 중 나온 안건"], "번호는 뗀다"
pieces = [(p.context, p.content) for p in load_minutes(tm).pieces]
assert pieces == [("회의 개요", "축제 준비를 논의함"), ("결정 사항", "장소는 광장"),
                  ("할 일", "현수막 주문 (담당 지수, 기한 수요일)"), ("할 일", "자원봉사자 모집"),
                  ("이야기 중 나온 안건", "다음 회의 일정: 금요일 3시")], pieces
# 지난 할 일(store.minutes_todos)과 같은 줄 모양이어야 회의 RAG 쪽이 담당·기한을 읽는다
assert [c for k, c in pieces if k == "할 일"] == store.minutes_todos(DOC)

# ---- 2) 확정하면 보낸다. 초안 저장은 보내지 않는다 ----
m2 = new(cl, "F-2", date="2026-12-08")
saved = confirm(cl, m2)
assert len(fake.calls) == 1, "초안 저장은 보내지 않고 확정 때 한 번"
call = fake.calls[0]
assert call["docId"] == DOC_OFFSET + m2 and call["version"] == 2 and call["ws"] == 1 and call["title"] == "F-2 회의록"
assert call["callback"] == "http://127.0.0.1:8000" + CALLBACK_PATH, "끝의 / 는 뗀다"
assert call["minutes"]["confirmedAt"] and call["minutes"]["meetingId"] == m2
assert saved["ragStatus"] == "sent" and saved["ragError"] is None, saved

# ---- 3) 콜백: ready 면 회의와 문서를 잇고, 다음 회의의 지난 회의록 검색 범위에 들어간다 ----
m3 = new(cl, "F-3", date="2026-12-15")
with pool.connection() as conn:
    assert store.earlier_minutes(conn, m3) == [], "잇기 전에는 검색 범위에 없음"
cb = {"sourceType": "minutes", "docId": DOC_OFFSET + m2, "docVersion": "1", "status": "ready", "errorCode": None, "chunkCount": 5}
assert cl.post(CALLBACK_PATH, json=cb).json() == {"accepted": True, "result": "stale"}, "옛 version 결과는 버린다"
assert cl.get(f"/wherewe/meetings/{m2}").json()["minutes_doc_id"] is None
cb["docVersion"] = "2"
assert cl.post(CALLBACK_PATH, json=cb).json()["result"] == "stored"
assert cl.get(f"/wherewe/meetings/{m2}").json()["minutes_doc_id"] == DOC_OFFSET + m2
assert cl.get(f"/wherewe/meetings/{m2}/minutes").json()["ragStatus"] == "ready"
with pool.connection() as conn:
    assert [d["docId"] for d in store.earlier_minutes(conn, m3)] == [DOC_OFFSET + m2]
assert cl.post(CALLBACK_PATH, json={**cb, "docId": 205}).status_code == 404, "WhereWe 가 넣은 문서가 아니면 404"
assert cl.post(CALLBACK_PATH, json={**cb, "sourceType": "upload"}).status_code == 404
assert cl.post(CALLBACK_PATH, json={**cb, "status": "done"}).status_code == 400
assert cl.post(CALLBACK_PATH, json={**cb, "docVersion": "v2"}).status_code == 400
assert cl.post(CALLBACK_PATH, json={**cb, "docId": DOC_OFFSET + 999}).json()["result"] == "stale", "모르는 회의"

# ---- 4) 실패 콜백 ----
m4 = new(cl, "F-4")
confirm(cl, m4)
r = cl.post(CALLBACK_PATH, json={**cb, "docId": DOC_OFFSET + m4, "status": "failed", "errorCode": "NO_TEXT"})
assert r.json()["result"] == "stored"
got = cl.get(f"/wherewe/meetings/{m4}/minutes").json()
assert got["ragStatus"] == "failed" and got["ragError"] == "NO_TEXT"
assert cl.get(f"/wherewe/meetings/{m4}").json()["minutes_doc_id"] is None

# ---- 5) 못 보내도 확정은 성공. 이유를 남기고, 다시 보내기로 보낼 수 있다 ----
cl_nobase = client(MinutesIndexer("", submit=fake))
m5 = new(cl_nobase, "F-5")
got = confirm(cl_nobase, m5)
assert got["status"] == "confirmed" and got["ragStatus"] == "not_sent" and "BACKEND_BASE_URL" in got["ragError"]
cl_fail = client(MinutesIndexer("http://x", submit=FakeSubmit(fail=True)))
m6 = new(cl_fail, "F-6")
got = confirm(cl_fail, m6)
assert got["status"] == "confirmed" and got["ragStatus"] == "not_sent" and "ConnectionError" in got["ragError"]


def boom(conn, mid):
    raise RuntimeError("예상 못 한 오류")


m7 = new(client(boom), "F-7")
got = confirm(client(boom), m7)
assert got["status"] == "confirmed" and got["ragStatus"] == "not_sent", "보내기 쪽 오류도 확정을 막지 않는다"

n = len(fake.calls)
r = cl.post(f"/wherewe/meetings/{m6}/minutes/rag")
assert r.status_code == 200 and r.json()["ragStatus"] == "sent" and r.json()["ragError"] is None and len(fake.calls) == n + 1
m8 = new(cl, "F-8")
cl.put(f"/wherewe/meetings/{m8}/minutes", json={"doc": DOC, "status": "draft", "baseVersion": None})
assert cl.post(f"/wherewe/meetings/{m8}/minutes/rag").json()["error"] == "NOT_CONFIRMED"
assert cl.post("/wherewe/meetings/999/minutes/rag").status_code == 404
assert client(None).post(f"/wherewe/meetings/{m6}/minutes/rag").status_code == 503, "RAG 가 꺼져 있으면 503"
assert client(None).put(f"/wherewe/meetings/{m8}/minutes",
                        json={"doc": DOC, "status": "confirmed", "baseVersion": 1}).json()["ragStatus"] is None, "꺼져 있으면 보내지 않음"

# ---- 5-1) 팀에 같은 버전이 이미 있을 때: 콜백이 다시 오지 않으므로 ready 면 바로 잇고, 처리 중이면 기다린다 ----
m9 = new(client(MinutesIndexer("http://x", submit=FakeSubmit(reply={"enqueued": False, "ignored": False, "status": "ready"}))), "F-9")
got = confirm(client(MinutesIndexer("http://x", submit=FakeSubmit(reply={"enqueued": False, "ignored": False, "status": "ready"}))), m9)
assert got["ragStatus"] == "ready", got
assert cl.get(f"/wherewe/meetings/{m9}").json()["minutes_doc_id"] == DOC_OFFSET + m9
m10 = new(cl, "F-10")
got = confirm(client(MinutesIndexer("http://x", submit=FakeSubmit(reply={"enqueued": False, "ignored": False, "status": "embedding"}))), m10)
assert got["ragStatus"] == "sent" and cl.get(f"/wherewe/meetings/{m10}").json()["minutes_doc_id"] is None
m11 = new(cl, "F-11")
got = confirm(client(MinutesIndexer("http://x", submit=FakeSubmit(reply={"enqueued": False, "ignored": True, "status": "ready"}))), m11)
assert got["ragStatus"] == "not_sent" and "더 새 버전" in got["ragError"]

# ---- 6) 진짜 팀 접수 함수: 시험 DB 의 팀 대기열에 회의록이 들어간다 (임베딩은 하지 않음) ----
from wherewe.team_api import submit_minutes

doc_id = DOC_OFFSET + m2
with connect(URL) as conn:
    try:
        cb_url = "http://127.0.0.1:8000" + CALLBACK_PATH
        assert submit_minutes(doc_id, 2, 1, "F-2 회의록", call["minutes"], cb_url, conn=conn) == \
            {"enqueued": True, "ignored": False, "status": "queued"}
        job = conn.execute("SELECT doc_version, workspace_id, payload FROM rag_jobs WHERE source_type = 'minutes' AND doc_id = %s",
                           (doc_id,)).fetchone()
        assert job[0] == "2" and job[1] == 1 and job[2]["minutes"]["meetingId"] == m2 and job[2]["callbackUrl"].endswith(CALLBACK_PATH)
        assert submit_minutes(doc_id, 1, 1, "F-2 회의록", call["minutes"], cb_url, conn=conn)["ignored"], "더 낮은 version 은 팀이 무시한다"
        assert submit_minutes(doc_id, 2, 1, "F-2 회의록", call["minutes"], cb_url, conn=conn) == \
            {"enqueued": False, "ignored": False, "status": "queued"}, "같은 version 은 작업을 다시 넣지 않는다"
        conn.execute("UPDATE rag_documents SET status = 'ready' WHERE source_type = 'minutes' AND doc_id = %s", (doc_id,))
        assert submit_minutes(doc_id, 2, 1, "F-2 회의록", call["minutes"], cb_url, conn=conn)["status"] == "ready"
        bad = {**call["minutes"], "sections": "x"}
        try:
            submit_minutes(doc_id, 3, 1, "F-2 회의록", bad, "http://x/cb", conn=conn)
            raise AssertionError("형식이 틀리면 접수 전에 막혀야 함")
        except IngestError:
            pass
    finally:
        conn.execute("DELETE FROM rag_jobs WHERE source_type = 'minutes' AND doc_id = %s", (doc_id,))
        conn.execute("DELETE FROM rag_documents WHERE source_type = 'minutes' AND doc_id = %s", (doc_id,))

pool.close()
print("OK  test_minutes_rag")
