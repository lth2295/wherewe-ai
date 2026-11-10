"""② 시험 (모델 없이). 실행: python wherewe/tests/test_agent2.py"""
import json, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.agents.agent2 import review
from wherewe.agents.tools import Toolbox

class Seq:
    def __init__(self, r): self.r = list(r)
    def generate(self, s, u, t):
        class R: pass
        x = R(); x.text = self.r.pop(0) if self.r else "{}"; return x

utt = [{"seq": i, "text": t} for i, t in enumerate(["정원 기본값 서른 명으로 해요", "그럼 그렇게 가요", "인터뷰 질문지는 필요해요", "누가 할지는 나중에요"], 1)]
board = {"agendas": [{"agendaId": 1, "status": "DECIDED", "summary": [{"text": "정원은 「서른 명」으로 정함", "evidenceSeqs": [1, 2]}, {"text": "기한은 5일까지", "evidenceSeqs": [3]}],
         "decisionPoints": [{"decisionPointId": 1, "status": "DECIDED", "decisionText": "정원 기본값은 30명", "evidenceSeqs": [1, 2]},
                            {"decisionPointId": 2, "status": "DECISION_CHECK", "decisionText": "책 선정은 투표", "evidenceSeqs": [3]}],
         "todos": [{"id": "t1", "task": "인터뷰 질문지 정리", "assigneeName": None, "dueText": None, "evidenceSeqs": [3, 4]}]}]}
past = [{"text": "정원 기본값은 20명으로 한다", "doc": 1, "title": "A1 회의록", "score": .8}]
good = '{"decision":0,"text":"지난 회의에서는 20명이었는데 이번에는 30명으로 나와 달라 보여요","past_ref":"정원 기본값은 20명으로 한다","evidence_seqs":[1]}'
fake = '{"decision":0,"text":"지어낸 근거라 달라 보여요","past_ref":"검색에 없는 줄","evidence_seqs":[1]}'
llm = Seq(['{"conflicts":[' + good + ',' + fake + ']}'])
tb = Toolbox(board, utt, search_fn=lambda q, k: past)
r = review(tb, llm)
kinds = [i["kind"] for i in r["items"]]
assert kinds.count("conflict") == 1, "검색에 없는 근거로 만든 충돌은 코드가 버린다"
assert "weak" in kinds and "open_todo" in kinds and "citation" in kinds     # 약한 합의, 빈 담당·기한, 근거에 없는 '5일'
assert any("5일" in i["why"] for i in r["items"] if i["kind"] == "citation"), "근거 줄에 없는 '5일까지'를 잡아야 한다"
assert r["llmCalls"] == 1

# ①의 기록이 있으면: 알림·보류한 것만 올리고 ①이 거른 것은 올리지 않는다
a1 = {"alerts": [], "held": ["todo@3"]}
tb = Toolbox(board, utt, search_fn=None); r = review(tb, Seq([]), a1=a1)
k = [(i["kind"], i["target"]) for i in r["items"]]
assert ("held", "인터뷰 질문지 정리") in k and not [i for i in r["items"] if i["kind"] == "open_todo"], k
print("② 시험 통과 (근거 없는 충돌 버림, 약한 합의, 근거 확인, ① 기록 연동)")
