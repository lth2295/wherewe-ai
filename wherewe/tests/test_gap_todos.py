"""보드에 없는 할 일 찾기 시험 (wherewe/docs/GAP_TODOS.md). 모델은 가짜.
실행: python wherewe/tests/test_gap_todos.py
- 1부(DB 없음): 코드 검사 — 근거, 보드 중복, 결정 되풀이, 담당·기한 확인, "이름:"이 글에 붙은 화면 발언
- 2부(시험 DB 있을 때): RealAI.gap_todos 실행 기록과 GET /wherewe/meetings/{id}/gap-todos
"""
import json, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.agents.gap_todos import build_user, check, find_gap_todos, speaker_of
from wherewe.team_api import Reply

# E2E 1차 대본 모양: 화면에서 적은 발언은 화자 칸이 비고 글에 "이름:"이 붙는다
TEXT = ["지수: 그럼 심사는 참가자 투표 50%, 심사위원 50%로 할게요.", "준호: 좋아요.",
        "지수: 할 일 정리할게요. 참가 신청 폼은 민지님이 수요일까지 만들어 주세요.", "민지: 네.",
        "준호: 상품 예산은 제가 알아볼게요.", "지수: 언제까지 될까요?", "준호: 견적이 와 봐야 해서 날짜는 아직 모르겠어요.",
        "지수: 심사위원 섭외도 금요일까지는 해야 해요.", "민지: 그건 누가 하죠?", "지수: 일단 올려 두고 담당은 다음에 정해요."]
LINES = [{"seq": i + 1, "speaker": "", "text": t} for i, t in enumerate(TEXT)]
BOARD = {"basedOnSeq": 2, "agendas": [{"agendaId": 1, "decisionPoints": [
    {"status": "DECIDED", "decisionText": "심사는 투표 50%, 심사위원 50%", "evidenceSeqs": [1, 2]}],
    "todos": [{"task": "심사를 투표 50%로 하기", "assigneeName": "", "dueText": "", "evidenceSeqs": [1]}]}]}

assert speaker_of(LINES[2]) == "지수" and speaker_of({"speaker": "은비", "text": "네"}) == "은비"
u = build_user(LINES, BOARD)
assert "3. 지수: 할 일 정리할게요" in u and "지수: 지수:" not in u and "할 일: 심사를 투표 50%로 하기" in u
assert "1. 은비: 시작할게요" in build_user([{"seq": 1, "speaker": "은비", "text": "시작할게요"}], {})

P = [
    {"task": "참가 신청 폼 만들기", "owner": "민지", "due": "수요일", "evidence_seqs": [3, 4]},
    {"task": "상품 예산 알아보기", "owner": "준호", "due": "", "evidence_seqs": [5, 6, 7]},
    {"task": "심사위원 섭외", "owner": "지수", "due": "금요일까지", "evidence_seqs": [8, 9, 10]},   # 담당을 지어냄 → 비움
    {"task": "심사 비율 정하기", "owner": "", "due": "", "evidence_seqs": [1]},                      # 보드 할 일과 겹침
    {"task": "투표 진행", "owner": "", "due": "", "evidence_seqs": [2]},                             # 결정 근거 안 → 결정 되풀이
    {"task": "신청 폼 공유", "owner": "", "due": "", "evidence_seqs": [4]},                          # 앞서 찾은 것과 겹침
    {"task": "없는 줄", "owner": "", "due": "", "evidence_seqs": [99]},
    {"task": "", "owner": "", "due": "", "evidence_seqs": [5]},
    {"task": "기한 지어냄", "owner": "준호", "due": "다음 주 월요일", "evidence_seqs": [5]},           # 앞서 찾은 것과 겹침(5)
]
kept, dropped = check(P, LINES, BOARD)
assert [k["task"] for k in kept] == ["참가 신청 폼 만들기", "상품 예산 알아보기", "심사위원 섭외"], kept
assert kept[0]["owner"] == "민지" and kept[0]["due"] == "수요일" and kept[0]["evidenceSeqs"] == [3, 4]
assert kept[1]["owner"] == "준호" and kept[1]["due"] == "", "'제가'를 말한 사람이 담당, 묻는 말의 '까지'는 기한이 아님"
assert kept[2]["owner"] == "" and kept[2]["due"] == "금요일까지" and "담당 '지수'" in kept[2]["notes"][0], kept[2]
why = {d["task"]: d["why"] for d in dropped}
assert why["심사 비율 정하기"].startswith("보드 할 일") and why["투표 진행"] == "결정을 다시 적음"
assert why["신청 폼 공유"].startswith("앞서 찾은") and why["없는 줄"].startswith("근거 줄") and why[""] == "할 일 글이 없음"
assert why["기한 지어냄"].startswith("앞서 찾은")
k2, _ = check([{"task": "상품 예산 알아보기", "owner": "준호", "due": "다음 주 월요일", "evidence_seqs": [5, 6]}], LINES, BOARD)
assert k2[0]["due"] == "" and k2[0]["owner"] == "준호", "근거에 없는 기한은 비운다"
k3, d3 = check([{"task": "x", "owner": "", "due": "", "evidence_seqs": ["a"]}], LINES, BOARD)
assert not k3 and d3[0]["why"].startswith("근거 줄")


class LLM:
    def __init__(self, reply):
        self.reply, self.calls = reply, 0

    def generate(self, system, user, timeout_s):
        self.calls += 1
        if isinstance(self.reply, Exception):
            raise self.reply
        return Reply(self.reply if isinstance(self.reply, str) else json.dumps(self.reply, ensure_ascii=False), input_tokens=300, output_tokens=40)


r = find_gap_todos(LLM({"todos": P[:3]}), LINES, BOARD)
assert len(r["todos"]) == 3 and r["proposed"] == 3 and r["raw"]
assert find_gap_todos(LLM("x"), [], BOARD)["todos"] == [], "발언이 없으면 모델을 안 부른다"
try:
    find_gap_todos(LLM("모르겠어요"), LINES, BOARD)
    raise AssertionError("JSON 이 아니면 실패해야 한다")
except ValueError:
    pass
print("할 일 찾기 코드 검사 시험 통과 (근거, 보드 중복, 결정 되풀이, 앞서 찾은 것, 담당·기한 확인, 화면 발언 화자)")

# ---- 2부: 서버 (시험 DB) ----
from wherewe.db.db import database_url, connect
URL = database_url(test=True)
if not URL:
    print("2부 건너뜀: 시험 DB 주소 없음")
    sys.exit(0)
from psycopg.conninfo import conninfo_to_dict
assert conninfo_to_dict(URL).get("dbname", "").endswith("test"), "시험 DB 이름은 test 로 끝나야 함"

from fastapi import FastAPI
from fastapi.testclient import TestClient
import server.service                       # noqa: F401
from wherewe.db.migrate import migrate
from wherewe.db.db import make_pool
from wherewe.api.routes import make_router
from wherewe.api.real_ai import RealAI

with connect(URL) as c:
    migrate(c)
pool = make_pool(URL, max_size=2)
try:
    def make(llm):
        ai = RealAI(llm=llm, timeout_s=5, search=lambda *a, **k: [], real_ask=False, real_review=False)
        app = FastAPI()
        app.include_router(make_router(pool, ai=ai))
        return TestClient(app), ai

    cl, ai = make(LLM({"todos": P}))
    mid = cl.post("/wherewe/meetings", json={"title": "할 일 찾기 시험"}).json()["id"]
    assert cl.get(f"/wherewe/meetings/{mid}/gap-todos").json() == {"status": "none", "runId": None, "todos": []}
    cl.post(f"/wherewe/meetings/{mid}/utterances", json={"lines": [{"seq": l["seq"], "text": l["text"]} for l in LINES]})
    assert cl.put(f"/internal/meetings/{mid}/agenda-board", json={"version": 1, **BOARD}).status_code == 200
    with pool.connection() as conn:
        out = ai.gap_todos(conn, mid)
    assert out["status"] == "done" and out["count"] == 3, out
    g = cl.get(f"/wherewe/meetings/{mid}/gap-todos").json()
    assert g["status"] == "done" and [t["task"] for t in g["todos"]] == ["참가 신청 폼 만들기", "상품 예산 알아보기", "심사위원 섭외"]
    assert g["todos"][0] == {"task": "참가 신청 폼 만들기", "owner": "민지", "due": "수요일", "evidenceSeqs": [3, 4]}
    rn = cl.get(f"/wherewe/runs/{out['runId']}").json()
    assert rn["kind"] == "gap_todos" and rn["llm_calls"] == 1 and rn["input_tokens"] == 300 and rn["status"] == "done"
    assert [t["tool"] for t in rn["toolCalls"]] == ["get_board", "get_utterances", "save_gap_todos"]
    saved = rn["toolCalls"][2]["result"]
    assert len(saved["dropped"]) == 6 and saved["raw"].startswith("{")

    # (12-15) 팀 마지막 보드가 찾기보다 늦게 와 같은 할 일을 올리면, 읽을 때 근거 줄이 겹치는 것을 다시 뺀다 (실제 회의 기록에서 찾음)
    import copy
    late = copy.deepcopy(BOARD)
    late["agendas"][0].setdefault("todos", []).append({"id": "late", "task": "상품 예산 견적 받기", "assigneeName": "준호", "evidenceSeqs": [5]})
    assert cl.put(f"/internal/meetings/{mid}/agenda-board", json={"version": 2, **late}).status_code == 200
    g = cl.get(f"/wherewe/meetings/{mid}/gap-todos").json()
    assert [t["task"] for t in g["todos"]] == ["참가 신청 폼 만들기", "심사위원 섭외"] and g["droppedLate"] == 1, g

    # 보드가 없어도 찾는다 (팀 서버가 보드를 못 보낸 회의)
    cl2, ai2 = make(LLM({"todos": P[:1]}))
    mid2 = cl2.post("/wherewe/meetings", json={"title": "보드 없음"}).json()["id"]
    cl2.post(f"/wherewe/meetings/{mid2}/utterances", json={"lines": [{"seq": l["seq"], "text": l["text"]} for l in LINES]})
    with pool.connection() as conn:
        assert ai2.gap_todos(conn, mid2)["count"] == 1

    # 모델 오류: failed 로 남고 todos 는 비어 있다 (화면은 보드 할 일만 쓴다)
    cl3, ai3 = make(LLM(TimeoutError("느림")))
    with pool.connection() as conn:
        o3 = ai3.gap_todos(conn, mid2)
    assert o3["status"] == "failed" and o3["errorCode"] == "TimeoutError"
    g3 = cl3.get(f"/wherewe/meetings/{mid2}/gap-todos").json()
    assert g3["status"] == "failed" and g3["todos"] == [], "가장 나중 실행이 실패면 앞 실행 결과도 쓰지 않는다"
    assert cl.get("/wherewe/meetings/999999/gap-todos").status_code == 404
    print("할 일 찾기 서버 시험 통과 (실행 기록, gap-todos API, 늦게 온 보드와 겹침, 보드 없음, 모델 오류)")
finally:
    pool.close()
