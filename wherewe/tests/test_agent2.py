"""② 시험 (모델 없이). 실행: python wherewe/tests/test_agent2.py"""
import json, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.agents.agent2 import late_board_item, merge_same_todo, review, weak_items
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
# 충돌의 오늘 근거 줄이 그 결정(근거 [1, 2])과 하나도 안 겹치면 버린다 (2차 고침 2, A6 판정 13번). 결정 번호가 글이어도 읽는다
off = '{"decision":"0","text":"지난 회의에서는 20명이었는데 이번에는 30명으로 나와 달라 보여요","past_ref":"정원 기본값은 20명으로 한다","evidence_seqs":[4]}'
r = review(Toolbox(board, utt, search_fn=lambda q, k: past), Seq(['{"conflicts":[' + off + ']}']))
assert not [i for i in r["items"] if i["kind"] == "conflict"], r["items"]
r = review(Toolbox(board, utt, search_fn=lambda q, k: past), Seq(['{"conflicts":[' + off.replace("[4]", "[2, 4]") + ']}']))
assert [i["evidenceSeqs"] for i in r["items"] if i["kind"] == "conflict"] == [[2, 4]], r["items"]
r = review(Toolbox(board, utt, search_fn=lambda q, k: past), Seq(['{"conflicts":[' + off + ']}']), fixes=False)
assert [i["kind"] for i in r["items"]].count("conflict") == 1, "고치기 전 규칙은 줄이 있기만 하면 둔다"

# ①의 기록이 있으면: 알림·보류한 것만 올리고 ①이 거른 것은 올리지 않는다
a1 = {"alerts": [], "held": ["todo@3"]}
tb = Toolbox(board, utt, search_fn=None); r = review(tb, Seq([]), a1=a1)
k = [(i["kind"], i["target"]) for i in r["items"]]
assert ("held", "인터뷰 질문지 정리") in k and not [i for i in r["items"] if i["kind"] == "open_todo"], k

# 같은 할 일 묶기: 12-08 진짜 모델 실행에서 나온 모양 그대로 (① 빈 담당 알림 [5,6] + 지난 할 일 이어서 [6] → 오늘 할 일 [5,6] 하나)
b2 = {"agendas": [{"agendaId": 1, "decisionPoints": [], "todos": [
    {"task": "온보딩을 3단계로 줄여야 해요.", "evidenceSeqs": [3, 4]},
    {"task": "첫 화면에서 회원가입을 건너뛰고 먼저 둘러볼 수 있게 해야 해요.", "evidenceSeqs": [5, 6]}]}]}
got = merge_same_todo([
    {"kind": "open_todo", "target": "회원가입 건너뛰기 담당과 기한이 비어 있어요.", "why": "①이 회의 중 알림: 담당·기한 없음", "evidenceSeqs": [5, 6]},
    {"kind": "carry_over", "target": "온보딩 단계를 3단계로 줄여야 해요.", "why": "지난 회의 할 일을 이어서 진행 중", "evidenceSeqs": [4]},
    {"kind": "carry_over", "target": "첫 화면에서 회원가입을 건너뛸 수 있게 허용해야 해요.", "why": "지난 회의 할 일을 이어서 진행 중", "evidenceSeqs": [6]},
    {"kind": "weak", "target": "결정 후보", "why": "합의가 약함", "evidenceSeqs": [5]}], b2)
assert [i["kind"] for i in got] == ["open_todo", "carry_over", "weak"], got          # 3번째가 1번째에 묶이고, 할 일이 아닌 종류는 그대로
assert got[0]["why"] == "①이 회의 중 알림: 담당·기한 없음 · 지난 회의 할 일을 이어서 진행 중" and got[0]["alsoKinds"] == ["carry_over"]
assert got[0]["evidenceSeqs"] == [5, 6] and "alsoKinds" not in got[1]
# 어느 할 일인지 가를 수 없으면(두 할 일과 똑같이 겹침, 보드에 없는 줄) 묶지 않는다
b3 = {"agendas": [{"todos": [{"task": "가", "evidenceSeqs": [1, 2]}, {"task": "나", "evidenceSeqs": [2, 3]}]}]}
two = [{"kind": "open_todo", "target": "가?", "why": "a", "evidenceSeqs": [2]}, {"kind": "carry_over", "target": "나?", "why": "b", "evidenceSeqs": [2]},
       {"kind": "carry_over", "target": "다?", "why": "c", "evidenceSeqs": [9]}, {"kind": "carry_over", "target": "라?", "why": "c", "evidenceSeqs": [9]}]
assert len(merge_same_todo(two, b3)) == 4
# 보드 할 일과 안 겹치는 줄에서 ① 빈 담당 알림과 지난 할 일 이어서가 근거 줄이 똑같으면 묶고 지난 할 일을 앞에 보인다 (② 2차 C2 [4], REVIEW_CARRY_MERGE.md)
pair = [{"kind": "open_todo", "target": "예산 자료 수령의 담당자가 발언에 없어요.", "why": "①이 회의 중 알림: 담당 없음", "evidenceSeqs": [4]},
        {"kind": "open_todo", "target": "다른 일 담당 없음", "why": "x", "evidenceSeqs": [4, 5]},
        {"kind": "carry_over", "target": "예산 자료 구하기 (재민, 기한 미정)", "why": "지난 회의 할 일을 이어서 진행 중", "evidenceSeqs": [4]},
        {"kind": "carry_over", "target": "또 다른 지난 할 일", "why": "지난 회의 할 일을 이어서 진행 중", "evidenceSeqs": [4]},
        {"kind": "carry_over", "target": "줄 하나만 겹침", "why": "지난 회의 할 일을 이어서 진행 중", "evidenceSeqs": [5]}]
got = merge_same_todo(pair, b3)
assert [(i["kind"], i["target"]) for i in got] == [("carry_over", "예산 자료 구하기 (재민, 기한 미정)"), ("open_todo", "다른 일 담당 없음"),
                                                   ("carry_over", "또 다른 지난 할 일"), ("carry_over", "줄 하나만 겹침")], got
assert got[0]["alsoKinds"] == ["open_todo"] and got[0]["why"] == "지난 회의 할 일을 이어서 진행 중 · ①이 회의 중 알림: 담당 없음"
assert len(merge_same_todo(pair, b3, carry_lines=False)) == 5
# review 를 거쳐 저장된 목록에도 묶인 결과가 남는다 (① 알림과 지난 할 일이 같은 '인터뷰 질문지')
tb = Toolbox(board, utt, search_fn=None)
r = review(tb, Seq(['{"items":[{"todo":"질문지 초안","state":"ongoing","evidence_seqs":[4]}]}']),
           a1={"alerts": [{"kind": "open_todo", "text": "인터뷰 질문지 담당이 비어 있어요", "reason": "담당 없음", "evidenceSeqs": [3]}], "held": []},
           past_todos=["질문지 초안"])
todo_items = [i for i in r["items"] if i["kind"] in ("open_todo", "carry_over")]
assert len(todo_items) == 1 and todo_items[0]["alsoKinds"] == ["carry_over"] and todo_items[0]["evidenceSeqs"] == [3, 4], r["items"]
# 보드에 없는 할 일이라도 근거 줄이 똑같은 알림은 묶는다 (A3 [29] 두 번). 줄이 다르면 안 묶는다
same = [{"kind": "open_todo", "target": "알림 시각 담당 없음", "why": "x", "evidenceSeqs": [29]},
        {"kind": "open_todo", "target": "알림 시각은 나중에", "why": "y", "evidenceSeqs": [29]},
        {"kind": "open_todo", "target": "다른 줄", "why": "z", "evidenceSeqs": [29, 30]}]
got = merge_same_todo(same, {"agendas": []})
assert len(got) == 2 and got[0]["why"] == "x · y" and got[1]["target"] == "다른 줄", got

# 보류 키가 마지막 보드에 없으면(보드가 바뀌어 할 일이 사라짐) 올리지 않는다 (2차 고침 3, A6 "자, 시작할게요")
tb = Toolbox(board, utt, search_fn=None)
r = review(tb, Seq([]), a1={"alerts": [], "held": ["todo@2", "todo@99"]})
assert not [i for i in r["items"] if i["kind"] == "held"], r["items"]
# 고치기 전 규칙(평가 비교용): 그 줄의 발언으로 보인다
tb = Toolbox(board, utt, search_fn=None)
r = review(tb, Seq([]), a1={"alerts": [], "held": ["todo@2", "todo@99"]}, fixes=False)
h = [i for i in r["items"] if i["kind"] == "held"]
assert h[0]["target"].startswith("발언 2번에서 나온 할 일: 그럼 그렇게 가요") and h[0]["evidenceSeqs"] == [2], h
assert h[1]["target"] == "todo@99" and h[1]["evidenceSeqs"] == [], "없는 줄이면 키 그대로"

# 결정을 다시 적은 할 일은 지난 할 일로 넘기지 않는다 (담당 없음 + 근거가 정해진 결정 안). 담당이 있거나 근거가 밖이면 넘긴다
from wherewe.api.store import board_todos
bb = {"agendas": [{"decisionPoints": [{"status": "DECIDED", "evidenceSeqs": [40, 41]}, {"status": "DECISION_CHECK", "evidenceSeqs": [70]}],
                   "todos": [{"task": "MVP에 세 가지 넣기", "evidenceSeqs": [40]},
                             {"task": "MVP 문서 정리", "assigneeName": "민지", "evidenceSeqs": [41]},
                             {"task": "흐름도 초안", "dueText": "금요일", "evidenceSeqs": [41, 53]},
                             {"task": "확인 중인 결정", "evidenceSeqs": [70]}]}]}
assert board_todos(bb) == ["MVP 문서 정리 (담당 민지)", "흐름도 초안 (기한 금요일)", "확인 중인 결정"], board_todos(bb)
# ① 기록이 없으면 ② 가 결정을 다시 적은 할 일의 빈 담당 항목을 거른다. ① 기록이 있으면 ① 의 판단을 따른다 (2차 고침 1, A6 T26)
be = {"agendas": [{"agendaId": 1, "status": "DECIDED", "summary": [],
                   "decisionPoints": [{"decisionPointId": 1, "status": "DECIDED", "decisionText": "정원 기본값은 30명", "evidenceSeqs": [1, 2]}],
                   "todos": [{"id": "e1", "task": "정원을 30명으로 정하기", "assigneeName": None, "dueText": None, "evidenceSeqs": [1]},
                             {"id": "t1", "task": "인터뷰 질문지 정리", "assigneeName": None, "dueText": None, "evidenceSeqs": [3, 4]}]}]}
r = review(Toolbox(be, utt, search_fn=None), Seq([]))
assert [i["target"] for i in r["items"] if i["kind"] == "open_todo"] == ["인터뷰 질문지 정리"], r["items"]
r = review(Toolbox(be, utt, search_fn=None), Seq([]), a1={"held": [], "alerts": [
    {"kind": "missing_owner_or_due", "text": "정원 30명 담당 없음", "reason": "x", "evidenceSeqs": [1]},
    {"kind": "missing_owner_or_due", "text": "질문지 담당 없음", "reason": "y", "evidenceSeqs": [3]}]})
assert [i["target"] for i in r["items"] if i["kind"] == "open_todo"] == ["정원 30명 담당 없음", "질문지 담당 없음"], r["items"]
r = review(Toolbox(be, utt, search_fn=None), Seq([]), fixes=False, a1={"held": [], "alerts": [
    {"kind": "missing_owner_or_due", "text": "정원 30명 담당 없음", "reason": "x", "evidenceSeqs": [1]},
    {"kind": "missing_owner_or_due", "text": "질문지 담당 없음", "reason": "y", "evidenceSeqs": [3]}]})
assert [i["target"] for i in r["items"] if i["kind"] == "open_todo"] == ["질문지 담당 없음"], "고치기 전 규칙은 거른다"
# 미결(UNDECIDED) 안건은 '아직 정해지지 않았어요'면 약한 합의로 올리지 않는다 (docs/REVIEW_UNDECIDED.md, 실제 회의·E2E 잡음 14개)
wb = {"agendas": [{"agendaId": 1, "status": "UNDECIDED", "summary": [], "todos": [], "decisionPoints": [
    {"decisionPointId": 1, "status": "UNDECIDED", "decisionText": "지난 일 점검에 대한 결정은 아직 정해지지 않았어요.", "evidenceSeqs": [1]},
    {"decisionPointId": 2, "status": "UNDECIDED", "decisionText": "월 사용량을 확인하기 전이라 승인 여부를 정하지 못함", "evidenceSeqs": [2]},
    {"decisionPointId": 3, "status": "UNDECIDED", "decisionText": "온라인으로만 받기로 했으며, 다만 담당자는 아직 정해지지 않았어요.", "evidenceSeqs": [3]},
    {"decisionPointId": 4, "status": "DECISION_CHECK", "decisionText": "자료를 빠르게 내도록 나서기로 한 것 같아요.", "evidenceSeqs": [4]},
    {"decisionPointId": 5, "status": "DECIDED", "decisionText": "정원은 30명", "evidenceSeqs": [1]}]}]}
got = weak_items(wb)
assert [w["evidenceSeqs"] for w in got] == [[3], [4]], got                          # 결정 말이 섞인 미결과 확인 필요만
assert got[0]["why"] == "결정처럼 적혔지만 팀 보드가 미결로 둠" and got[1]["why"] == "합의가 약함(DECISION_CHECK)"
assert len(weak_items(wb, fixes=False)) == 4, "고치기 전 규칙은 결정이 아닌 후보 모두"
r = review(Toolbox(wb, utt, search_fn=None), Seq([]))
assert [i["evidenceSeqs"] for i in r["items"] if i["kind"] == "weak"] == [[3], [4]], r["items"]
# 보드보다 먼저 읽은 창(scan@)의 알림을 마지막 보드로 다시 맞춘다 (docs/SCAN_BEFORE_BOARD.md, 실제 회의 21 scan@34)
lt = [{"task": "원본 파일 제출 가능 여부 확인해 보고", "assigneeName": "정책기획관", "dueText": None, "evidenceSeqs": [32, 33, 34, 35]},
      {"task": "질문지 정리", "assigneeName": "준호", "dueText": "금요일", "evidenceSeqs": [3, 4]}]
al = {"kind": "missing_owner_or_due", "text": "원본 파일 확인 요청에 담당과 기한이 없습니다.", "reason": "보드에 없는 새 할 일이며 담당과 기한이 없습니다.",
      "evidenceSeqs": [34, 35], "itemId": "scan@34", "missing": ["owner", "due"]}
got = late_board_item(al, lt)
assert got["target"] == "원본 파일 제출 가능 여부 확인해 보고 — 기한이 비어 있어요" and "보드에 없는" not in got["why"] and "기한 비어 있음" in got["why"], got
assert late_board_item({**al, "missing": ["owner"]}, lt) is None, "보드가 담당을 채웠으면 뺀다"
assert late_board_item({**al, "itemId": "todo@34"}, lt) is False, "보드 할 일에 낸 알림은 그대로"
assert late_board_item({**al, "evidenceSeqs": [50]}, lt) is False, "겹치는 보드 할 일이 없으면 그대로"
kept = late_board_item({**al, "missing": ["due"], "reason": "기한을 다음에 정하자고 했어요."}, lt)
assert kept["target"] == al["text"] and "기한을 다음에 정하자고 했어요." in kept["why"], "칸이 그대로면 글·이유를 남긴다"
lb = {"agendas": [{"agendaId": 1, "status": "DECIDED", "summary": [], "decisionPoints": [], "todos": lt}]}
lu = [{"seq": i, "text": f"발언 {i}"} for i in range(1, 40)]
r = review(Toolbox(lb, lu, search_fn=None), Seq([]), a1={"held": [], "alerts": [al, {**al, "itemId": "scan@3", "evidenceSeqs": [3], "missing": ["owner"]}]})
assert [i["target"] for i in r["items"] if i["kind"] == "open_todo"] == ["원본 파일 제출 가능 여부 확인해 보고 — 기한이 비어 있어요"], r["items"]
r = review(Toolbox(lb, lu, search_fn=None), Seq([]), late_board=False, a1={"held": [], "alerts": [al]})
assert [i["target"] for i in r["items"] if i["kind"] == "open_todo"] == [al["text"]], "고치기 전 비교는 그대로 옮긴다"
print("② 시험 통과 (근거 없는 충돌 버림, 결정과 상관없는 줄의 충돌 버림, 약한 합의(미결 '정해지지 않았어요'는 뺌), 근거 확인, ① 기록 연동, 같은 할 일 묶기, 같은 줄 묶기, 보류 글, 결정 다시 적은 할 일 빼기·거르기, 보드보다 먼저 읽은 창의 알림 다시 맞추기)")
