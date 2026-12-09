"""세 칸 답변(진짜 연결) 시험. 실제 Postgres 가 필요하다. 모델과 검색은 가짜를 끼워서 쓴다 (돈·모델 다운로드 없음).
준비·실행은 test_api_db.py 와 같다: WHEREWE_TEST_DATABASE_URL (DB 이름은 test 로 끝나야 함)
실행: python -m pytest wherewe/tests/test_ask_real.py   또는   python wherewe/tests/test_ask_real.py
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

from wherewe.db.migrate import migrate
from wherewe.db.db import make_pool
from wherewe.api.routes import make_router
from wherewe.api.real_ai import RealAI
from wherewe.team_api import Reply

with connect(URL) as c:
    migrate(c)
    c.execute("TRUNCATE wherewe_meetings, wherewe_agent_runs, wherewe_answers RESTART IDENTITY CASCADE")


class ScriptedLLM:
    """부를 때마다 미리 정한 답을 돌려준다. 받은 입력도 남긴다."""
    def __init__(self, *replies):
        self.replies, self.seen = list(replies), []

    def generate(self, system, user, timeout_s):
        self.seen.append(user)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return Reply(json.dumps(r, ensure_ascii=False), input_tokens=100, output_tokens=20)


class SpySearch:
    def __init__(self, hits=None, boom=None):
        self.calls, self.hits, self.boom = [], hits or [], boom

    def __call__(self, workspace_id, docs, query, k):
        self.calls.append({"ws": workspace_id, "docIds": [d["docId"] for d in docs], "query": query})
        if self.boom:
            raise self.boom
        return self.hits


POOLS = []


def _fail_hook(t, v, tb):                       # 시험이 중간에 실패해도 풀을 닫아 프로세스가 끝나게 한다 (실패 내용도 바로 보인다)
    import traceback
    traceback.print_exception(t, v, tb)
    for p in POOLS:
        p.close()


sys.excepthook = _fail_hook


def client(llm, search, ask_mode="fixed"):
    pool = make_pool(URL, max_size=3)
    POOLS.append(pool)
    app = FastAPI()
    app.include_router(make_router(pool, ai=RealAI(llm=llm, timeout_s=5, search=search, ask_mode=ask_mode)))
    return TestClient(app)


def meeting(cl, title, series=None, date=None, doc=None, lines=()):
    body = {"title": title, **({"series": series} if series else {}), **({"meetingDate": date} if date else {})}
    mid = cl.post("/wherewe/meetings", json=body).json()["id"]
    if lines:
        cl.post(f"/wherewe/meetings/{mid}/utterances", json={"lines": [{"seq": i + 1, "text": t} for i, t in enumerate(lines)]})
    if doc:
        assert cl.put(f"/wherewe/meetings/{mid}/minutes-doc", json={"docId": doc}).status_code == 200
    return mid


def ask(cl, q, mid=None):
    out = cl.post("/wherewe/ask", json={"question": q, **({"meetingId": mid} if mid else {})}).json()
    return out, cl.get(f"/wherewe/answers/{out['answerId']}").json(), cl.get(f"/wherewe/runs/{out['runId']}").json()


EMPTY = {"meeting": {"text": "", "cites": []}, "past": {"text": "", "cites": []}, "general": {"text": ""}}
LINES = ["이번 달 행사 이야기부터 해요", "정원 기본값은 30명으로 정했어요"]

# ---- minutes-doc 연결 ----
cl0 = client(ScriptedLLM(), SpySearch())
m0 = meeting(cl0, "연결 시험")
assert cl0.put(f"/wherewe/meetings/{m0}/minutes-doc", json={}).status_code == 400, "docId 가 없으면 400"
assert cl0.put(f"/wherewe/meetings/{m0}/minutes-doc", json={"docId": "7"}).status_code == 400
assert cl0.put("/wherewe/meetings/999/minutes-doc", json={"docId": 7}).status_code == 404
assert cl0.put(f"/wherewe/meetings/{m0}/minutes-doc", json={"docId": 7}).json() == {"meetingId": m0, "minutesDocId": 7}
assert cl0.get(f"/wherewe/meetings/{m0}").json()["minutes_doc_id"] == 7
assert cl0.put(f"/wherewe/meetings/{m0}/minutes-doc", json={"docId": None}).json()["minutesDocId"] is None

# ---- 1) 회의 칸: 근거 있는 답 ----
llm = ScriptedLLM({"meeting": {"text": "정원 기본값은 30명이에요 [회2]", "cites": [2]}, "past": {"text": "", "cites": []},
                   "general": {"text": "정원은 보통 장소 크기로 정해요"}})
spy = SpySearch()
cl = client(llm, spy)
m1 = meeting(cl, "현재 회의", lines=LINES)
out, ans, run = ask(cl, "정원 기본값이 뭐였죠?", m1)
assert out["status"] == "answered" and ans["meeting"]["cites"] == [2] and ans["past"] is None
assert ans["general"]["mark"] == "회의 내용이 아니라 일반 설명이에요"
assert run["kind"] == "answer" and run["status"] == "done" and run["llm_calls"] == 1
assert run["input_tokens"] == 100 and run["output_tokens"] == 20, "토큰이 실행 기록에 남는다"
assert [t["tool"] for t in run["toolCalls"]] == ["get_board", "get_utterances", "check_answer"] and spy.calls == [], "series 가 없으면 검색하지 않는다"
ck = run["toolCalls"][2]
assert ck["input"] == {"prompt": "v1"} and ck["result"]["kept"] == ["meeting", "general"] and ck["result"]["raw"].lstrip().startswith("{"), "모델 답 원문을 남긴다"
assert run["toolCalls"][1]["result"] == {"count": len(LINES), "pastDocs": 0}, "화면이 지난 회의록 찾기를 건너뛰는지 알 수 있다"
assert "30명" in llm.seen[0] and "[회2]" in llm.seen[0], "모델이 발언을 번호와 함께 받는다"

# ---- 2) 지난 회의록 칸: 범위(같은 모임·앞선 회의·문서 연결됨)만 검색 ----
meeting(cl, "A-1", "A", "2026-11-01", 101)
meeting(cl, "A-2", "A", "2026-11-08", 102)
meeting(cl, "A-문서없음", "A", "2026-11-05")
meeting(cl, "B-1", "B", "2026-11-02", 201)
meeting(cl, "A-미래", "A", "2026-11-20", 103)
cur = meeting(cl, "A-현재", "A", "2026-11-10", lines=LINES)
hit = {"doc": 102, "title": "A-2 (2026-11-08)", "text": "행사 장소는 시청 앞 광장으로 정했습니다", "score": 0.8}
llm = ScriptedLLM({"meeting": {"text": "", "cites": []}, "past": {"text": "행사 장소는 시청 앞 광장이었어요 [지1]", "cites": [1]},
                   "general": {"text": ""}})
spy = SpySearch([hit])
cl = client(llm, spy)
out, ans, run = ask(cl, "행사 장소가 어디였죠?", cur)
assert spy.calls == [{"ws": 1, "docIds": [101, 102], "query": "행사 장소가 어디였죠?"}], f"검색 범위: {spy.calls}"
assert out["status"] == "answered" and ans["past"]["cites"] == [1] and ans["meeting"] is None
assert [t["tool"] for t in run["toolCalls"]] == ["get_board", "get_utterances", "search_past_minutes", "check_answer"]
st = run["toolCalls"][2]
assert run["toolCalls"][1]["result"]["pastDocs"] == 2, "찾을 앞 회의록 2개 (101·102)"
assert st["result"]["docs"] == [102] and st["result"]["count"] == 1 and "광장" not in json.dumps(st["result"], ensure_ascii=False), "검색 기록에 본문은 남기지 않는다"
assert "시청 앞 광장" in llm.seen[0] and "A-2" in llm.seen[0]

# ---- 3) 근거가 틀리면 그 칸을 버리고 '나오지 않았어요' ----
llm = ScriptedLLM({"meeting": {"text": "정원 기본값은 50명이에요", "cites": [2]}, "past": {"text": "예전에 정했어요", "cites": [9]},
                   "general": {"text": ""}})
cl = client(llm, SpySearch([hit]))
out, ans, run = ask(cl, "정원이 몇 명이죠?", cur)
assert out["status"] == "not_found" and ans["meeting"] is None and ans["past"] is None
assert any("meeting 칸을 버림" in n for n in ans["notes"]) and any("past 칸을 버림" in n for n in ans["notes"])
assert run["status"] == "done", "근거 검사에서 버린 것은 실패가 아니다"
ck = run["toolCalls"][-1]
assert ck["tool"] == "check_answer" and ck["result"]["kept"] == [] and len(ck["result"]["dropped"]) == 2 and "50명" in ck["result"]["raw"]
# 글에는 [회2] 를 적고 cites 를 비운 답: 글 안 번호로 읽는다 (12-09 P4). 같은 근거 검사를 받는다
for txt, ok in [("정원 기본값은 30명이에요 [회2]", True), ("정원 기본값은 50명이에요 [회2]", False), ("정원 기본값은 30명이에요", False)]:
    cl = client(ScriptedLLM({"meeting": {"text": txt, "cites": []}, "past": {"text": "", "cites": []}, "general": {"text": ""}}), SpySearch([hit]))
    out, ans, run = ask(cl, "정원이 몇 명이죠?", cur)
    assert (out["status"] == "answered") == ok and (not ok or ans["meeting"]["cites"] == [2]), (txt, ans)

# ---- 4) 모델 오류 → failed, 기록은 남는다 ----
cl = client(ScriptedLLM(RuntimeError("모델 시간 초과")), SpySearch([hit]))
out, ans, run = ask(cl, "아무 질문", cur)
assert out["status"] == "failed" and ans["status"] == "failed" and ans["errorCode"] == "RuntimeError"
assert run["status"] == "failed" and run["stop_reason"] == "error" and run["error"] == "RuntimeError" and run["llm_calls"] == 1

# ---- 5) 검색이 실패해도 회의 칸은 답한다 ----
llm = ScriptedLLM({"meeting": {"text": "정원 기본값은 30명이에요", "cites": [2]}, "past": {"text": "", "cites": []}, "general": {"text": ""}})
cl = client(llm, SpySearch(boom=ConnectionError("검색 DB 꺼짐")))
out, ans, run = ask(cl, "정원 기본값이 뭐였죠?", cur)
assert out["status"] == "answered" and ans["meeting"]["cites"] == [2]
assert "지난 회의록 검색에 실패해 회의 내용만으로 답함" in ans["notes"]
assert run["status"] == "done" and run["toolCalls"][2]["error"] == "ConnectionError"

# ---- 6) 회의 없이 묻기: 회의·지난 회의록 칸은 비고 일반 설명만 ----
llm = ScriptedLLM({"meeting": {"text": "", "cites": []}, "past": {"text": "", "cites": []}, "general": {"text": "회의록은 결정과 할 일을 남기는 문서예요"}})
cl = client(llm, SpySearch())
out, ans, run = ask(cl, "회의록이 뭐예요?")
assert out["status"] == "not_found" and ans["general"]["text"].startswith("회의록은") and ans["meeting"] is None
assert [t["tool"] for t in run["toolCalls"]] == ["check_answer"] and run["meeting_id"] is None

# ---- 7) 에이전트 방식: 모델이 고른 말로 찾고, 범위·기록·호출 수가 고정 방식과 같은 규칙을 따른다 ----
tool = {"tool": "search_past_minutes", "args": {"query": "행사 개최 장소", "k": 3}}
past_ans = {"meeting": {"text": "", "cites": []}, "past": {"text": "행사 장소는 시청 앞 광장이었어요 [지1]", "cites": [1]}, "general": {"text": ""}}
llm = ScriptedLLM(tool, past_ans)
spy = SpySearch([hit])
cl = client(llm, spy, ask_mode="agent")
out, ans, run = ask(cl, "행사 장소가 어디였죠?", cur)
assert spy.calls == [{"ws": 1, "docIds": [101, 102], "query": "행사 개최 장소"}], f"모델이 고른 말로 같은 범위에서 찾음: {spy.calls}"
assert out["status"] == "answered" and ans["past"]["cites"] == [1]
assert [t["tool"] for t in run["toolCalls"]] == ["get_board", "get_utterances", "search_past_minutes", "check_answer"]
assert run["toolCalls"][2]["input"]["query"] == "행사 개최 장소" and "광장" not in json.dumps(run["toolCalls"][2]["result"], ensure_ascii=False)
assert run["llm_calls"] == 2 and run["status"] == "done"
# 지난 회의록이 이어진 회의가 없으면 찾지 않고 모델도 한 번만 부른다
llm = ScriptedLLM(tool)               # 모델이 찾으려 해도 찾을 곳이 없다: 검색은 불리지 않고, 도구 요청은 답이 아니라서 '나오지 않았어요'
spy = SpySearch([hit])
cl = client(llm, spy, ask_mode="agent")
solo = meeting(cl, "시리즈 없음", lines=LINES)
out, ans, run = ask(cl, "정원 기본값이 뭐였죠?", solo)
assert spy.calls == [] and run["llm_calls"] == 1 and out["status"] == "not_found", (spy.calls, out)
# 검색이 터지면 그때까지로 답하고 notes 에 남긴다. 실패로 끝내지 않는다
llm = ScriptedLLM(tool, {"meeting": {"text": "정원 기본값은 30명이에요", "cites": [2]}, "past": {"text": "", "cites": []}, "general": {"text": ""}})
cl = client(llm, SpySearch(boom=ConnectionError("검색 DB 꺼짐")), ask_mode="agent")
out, ans, run = ask(cl, "정원 기본값이 뭐였죠?", cur)
assert out["status"] == "answered" and any("검색에 실패" in n for n in ans["notes"]) and run["toolCalls"][2]["error"] == "ConnectionError"
assert run["status"] == "done"

for p in POOLS:                       # 닫지 않으면 연결 풀 일꾼이 남아 프로세스가 끝나지 않는다
    p.close()
print("OK: 세 칸 답변(진짜 연결) 시험 통과")
