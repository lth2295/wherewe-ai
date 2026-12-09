"""① 시험 (모델 없이). 실행: python wherewe/tests/test_agent1.py"""
import json, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.agents.agent1 import Agent1, candidates
from wherewe.agents.tools import Toolbox


class Seq:
    """미리 짠 답을 차례로 돌려주는 모델"""
    name = model = "seq"
    def __init__(self, replies): self.r = list(replies); self.seen = []
    def generate(self, system, user, t):
        self.seen.append(user)
        class R: pass
        x = R(); x.text = self.r.pop(0) if self.r else '{"final": {"decision": "안 함", "reason": "끝"}}'
        return x

utt = [{"seq": i, "text": f"줄{i}"} for i in range(1, 21)]
def board(now, todos): return {"basedOnSeq": now, "agendas": [{"agendaId": 1, "status": "OPEN", "decisionPoints": [], "todos": todos}]}
def todo(i, ev, owner=None, due=None): return {"id": f"t{i}", "task": "질문지 정리", "assigneeName": owner, "dueText": due, "evidenceSeqs": ev}

# 1) 후보: 담당·기한이 다 있으면 후보가 아니다. 번호가 바뀌어도 같은 후보다
assert candidates(board(10, [todo(1, [5], "민지", "금요일")]), [], set()) == []
a = candidates(board(10, [todo(1, [5])]), [], set()); b = candidates(board(11, [todo(9, [5])]), [], set())
assert a[0].key == b[0].key == "todo@5"

# 2) 에이전트: 읽고 → 알림 → 끝. 알림 기록에 atSeq 가 남는다
llm = Seq(['{"tool":"get_utterances","args":{"seqs":[5]}}',
           '{"tool":"emit_alert","args":{"kind":"missing_owner_or_due","missing":["owner","due"],"text":"담당과 기한이 아직 안 나왔어요","evidence_seqs":[5],"reason":"둘 다 비어 있음","item_id":"todo@5"}}',
           '{"final":{"decision":"알림","reason":"둘 다 비어 있음"}}'])
tb = Toolbox({}, utt); ag = Agent1(llm, tb)
ag.step(board(8, [todo(1, [5])]))
assert tb.alerts[0]["atSeq"] == 8 and ag.log[0]["decision"] == "알림" and ag.log[0]["toolCalls"] == 2
ag.step(board(9, [todo(1, [5])]))
assert len(ag.log) == 1, "이미 알린 후보는 다시 안 본다"

# 3) 미래 줄은 못 본다
tb2 = Toolbox({}, utt); tb2.now_seq = 8
assert not tb2.call("get_utterances", seqs=[12])["ok"]

# 4) 거짓말 막기: 알림이라고 끝냈지만 emit_alert 를 안 불렀으면 '안 함'
ag = Agent1(Seq(['{"final":{"decision":"알림","reason":"그냥"}}']), Toolbox({}, utt))
ag.step(board(8, [todo(1, [5])]))
assert ag.log[0]["decision"] == "안 함" and not ag.tb.alerts

# 5) 보류 → 때가 되면 다시 판단 (그 사이에는 안 부른다)
llm = Seq(['{"tool":"schedule_recheck","args":{"item_id":"todo@5","after_seq":12,"reason":"뒤에 나올 수 있음"}}',
           '{"final":{"decision":"보류","reason":"기다림"}}',
           '{"tool":"emit_alert","args":{"kind":"missing_owner_or_due","missing":["owner","due"],"text":"아직 담당·기한이 안 나왔어요","evidence_seqs":[5],"reason":"계속 비어 있음","item_id":"todo@5"}}',
           '{"final":{"decision":"알림","reason":"계속 비어 있음"}}'])
ag = Agent1(llm, Toolbox({}, utt))
ag.step(board(8, [todo(1, [5])])); n = ag.llm_calls
ag.step(board(10, [todo(1, [5])]))
assert ag.llm_calls == n, "보류 중에는 모델을 안 부른다"
ag.step(board(13, [todo(1, [5])]))
assert ag.log[-1]["decision"] == "알림" and ag.tb.alerts[0]["atSeq"] == 13

# 6) 고정 순서 방식: 모델 1번 호출, 코드가 알림을 낸다. 막힌 알림은 '안 함'
f = Seq(['{"decision":"알림","kind":"missing_owner_or_due","missing":["owner","due"],"text":"담당과 기한이 아직 안 나왔어요","evidence_seqs":[5],"reason":"비어 있음"}'])
ag = Agent1(f, Toolbox({}, utt), mode="fixed"); ag.step(board(8, [todo(1, [5])]))
assert ag.llm_calls == 1 and len(ag.tb.alerts) == 1
f = Seq(['{"decision":"알림","kind":"missing_owner_or_due","missing":["owner","due"],"text":"담당은 민지입니다","evidence_seqs":[5],"reason":"x"}'])
ag = Agent1(f, Toolbox({}, utt), mode="fixed"); ag.step(board(8, [todo(1, [5])]))
assert ag.log[0]["decision"] == "안 함" and not ag.tb.alerts, "담당을 채우는 표현은 코드가 막는다"
# 7) 호출 한도는 깨어날 때마다 새로 센다 (보류 후 다시 봐도 막히지 않는다)
llm = Seq(['{"tool":"get_utterances","args":{"seqs":[5]}}'] * 5 + ['{"tool":"schedule_recheck","args":{"item_id":"todo@5","after_seq":10,"reason":"기다림"}}',
           '{"final":{"decision":"보류","reason":"기다림"}}'] +
          ['{"tool":"get_utterances","args":{"seqs":[5]}}'] * 4 + ['{"tool":"emit_alert","args":{"kind":"missing_owner_or_due","missing":["owner","due"],"text":"아직 안 나왔어요","evidence_seqs":[5],"reason":"r","item_id":"todo@5"}}',
           '{"final":{"decision":"알림","reason":"r"}}'])
ag = Agent1(llm, Toolbox({}, utt)); ag.step(board(8, [todo(1, [5])])); ag.step(board(11, [todo(1, [5])]))
assert ag.log[-1]["decision"] == "알림", ag.log

# 8) 회의가 끝나면 남은 보류를 마무리한다. 이때는 schedule_recheck 를 쓸 수 없다
llm = Seq(['{"tool":"schedule_recheck","args":{"item_id":"todo@5","after_seq":40,"reason":"기다림"}}', '{"final":{"decision":"보류","reason":"기다림"}}',
           '{"tool":"schedule_recheck","args":{"item_id":"todo@5","after_seq":40,"reason":"또"}}',
           '{"tool":"emit_alert","args":{"kind":"missing_owner_or_due","missing":["owner","due"],"text":"끝까지 안 나왔어요","evidence_seqs":[5],"reason":"끝까지 비어 있음","item_id":"todo@5"}}',
           '{"final":{"decision":"알림","reason":"끝까지 비어 있음"}}'])
ag = Agent1(llm, Toolbox({}, utt)); ag.step(board(8, [todo(1, [5])]))
assert ag.held == {"todo@5"} and not ag.tb.alerts
ag.finish(board(8, [todo(1, [5])]))
assert ag.log[-1]["final"] and ag.log[-1]["decision"] == "알림" and ag.tb.alerts[0]["atSeq"] == 20 and not ag.held
# 9) 모델이 한 번 실패해도 다시 묻고, 계속 실패하면 그 후보만 '안 함'으로 두고 멈추지 않는다
class Flaky(Seq):
    def __init__(self, replies, fail): super().__init__(replies); self.fail = fail
    def generate(self, s, u, t):
        if self.fail > 0:
            self.fail -= 1; raise ValueError("빈 응답")
        return super().generate(s, u, t)
ag = Agent1(Flaky(['{"final":{"decision":"안 함","reason":"ok"}}'], fail=1), Toolbox({}, utt)); ag.step(board(8, [todo(1, [5])]))
assert ag.log[0]["decision"] == "안 함" and ag.model_errors == 0 and ag.llm_calls == 2
ag = Agent1(Flaky([], fail=9), Toolbox({}, utt)); ag.step(board(8, [todo(1, [5])]))
assert ag.log[0].get("modelError") and ag.model_errors == 1
# 10) 새 발언 읽기: 충돌은 검색 뒤에만 알릴 수 있고, 근거를 안 찾으면 막힌다
from wherewe.agents.agent1 import _parse
utt2 = [{"seq": i, "text": t} for i, t in enumerate(["기본값 서른 명으로 보이게 하면 어때요", "그럴까요"], 1)]
def mk(replies): return Agent1(Seq(replies), Toolbox({}, utt2, search_fn=lambda q, k: [{"text": "정원 기본값은 20명으로 한다", "score": .8}]))
bad = mk(['{"tool":"emit_alert","args":{"kind":"conflict","text":"지난번과 달라 보여요","evidence_seqs":[1],"reason":"30명","item_id":"scan@1","past_ref":"정원 기본값은 20명으로 한다"}}',
          '{"final":{"decision":"알림","reason":"x"}}'])
bad.scan(utt2, {}); assert not bad.tb.alerts and bad.log[0]["decision"] == "안 함", "검색 없이는 충돌을 못 알린다"
ok = mk(['{"tool":"search_past_minutes","args":{"query":"정원 기본값"}}',
         '{"tool":"emit_alert","args":{"kind":"conflict","text":"지난번 20명과 달라 보여요","evidence_seqs":[1],"reason":"30명 제안","item_id":"scan@1","past_ref":"정원 기본값은 20명으로 한다"}}',
         '{"final":{"decision":"알림","reason":"충돌"}}'])
ok.scan(utt2, {}); assert len(ok.tb.alerts) == 1 and ok.tb.alerts[0]["pastRef"] and ok.log[0]["scan"]
fx = Agent1(Seq(['{"claims":[{"seq":1,"kind":"value","query":"정원 기본값"}]}',
                 '{"alerts":[{"kind":"conflict","text":"지난번 20명과 달라 보여요","evidence_seqs":[1],"reason":"r","past_ref":"정원 기본값은 20명으로 한다","item_id":"scan@1"}]}']),
            Toolbox({}, utt2, search_fn=lambda q, k: [{"text": "정원 기본값은 20명으로 한다"}]), mode="fixed")
fx.scan(utt2, {}); assert len(fx.tb.alerts) == 1 and fx.llm_calls == 2
none = Agent1(Seq(['{"claims":[]}']), Toolbox({}, utt2), mode="fixed"); none.scan(utt2, {}); assert none.llm_calls == 1 and not none.tb.alerts
# 11) 새 발언 읽기는 도구를 8번까지 쓸 수 있다 (후보 판단은 6번)
many = ['{"tool":"get_board","args":{}}'] * 7 + ['{"tool":"search_past_minutes","args":{"query":"정원 기본값"}}',
        '{"tool":"emit_alert","args":{"kind":"conflict","text":"지난번 20명과 달라 보여요","evidence_seqs":[1],"reason":"r","item_id":"scan@1","past_ref":"정원 기본값은 20명으로 한다"}}',
        '{"final":{"decision":"알림","reason":"r"}}']
ag8 = Agent1(Seq(many), Toolbox({}, utt2, search_fn=lambda q, k: [{"text": "정원 기본값은 20명으로 한다"}])); ag8.scan(utt2, {})
assert ag8.log[0]["toolCalls"] == 8 and not ag8.tb.alerts, "9번째 도구 호출(emit_alert)은 막힌다"
# 12) 보류라고만 끝내면 코드가 기본 예약을 걸고, 후보를 닫지 않는다 (때가 되면 다시 판단)
llm = Seq(['{"final":{"decision":"보류","reason":"기다림"}}',
           '{"tool":"emit_alert","args":{"kind":"missing_owner_or_due","missing":["owner","due"],"text":"끝까지 안 나왔어요","evidence_seqs":[5],"reason":"r","item_id":"todo@5"}}',
           '{"final":{"decision":"알림","reason":"r"}}'])
ag = Agent1(llm, Toolbox({}, utt)); ag.step(board(8, [todo(1, [5])]))
assert ag.log[0]["decision"] == "보류" and ag.tb.rechecks[0]["afterSeq"] == 13 and "todo@5" in ag.held
ag.step(board(14, [todo(1, [5])]))
assert ag.log[-1]["decision"] == "알림"
# 8) 모델 답 원문을 판단 기록에 남긴다. JSON 으로 못 읽으면 이유에 그렇게 적는다 (S5 12-09: 이유가 빈칸인 "안 함")
raw_ok = '{"decision":"안 함","reason":"결정을 되풀이함"}'
ag = Agent1(Seq([raw_ok]), Toolbox({}, utt), mode="fixed"); ag.step(board(8, [todo(1, [5])]))
assert ag.log[0]["raw"] == raw_ok and ag.log[0]["reason"] == "결정을 되풀이함"
ag = Agent1(Seq(["알리지 않아도 될 것 같아요"]), Toolbox({}, utt), mode="fixed"); ag.step(board(8, [todo(1, [5])]))
assert ag.log[0]["decision"] == "안 함" and "JSON" in ag.log[0]["reason"] and ag.log[0]["raw"] == "알리지 않아도 될 것 같아요", ag.log
ag = Agent1(Seq(['{"final":{"decision":"안 함","reason":"r"}}']), Toolbox({}, utt)); ag.step(board(8, [todo(1, [5])]))
assert ag.log[0]["raw"] == '{"final":{"decision":"안 함","reason":"r"}}', "에이전트 방식은 마지막 답"
ag = Agent1(Seq([raw_ok, raw_ok]), Toolbox({}, utt), mode="fixed")
ag.step(board(8, [todo(1, [5]), {**todo(2, [7]), "task": "포스터"}]))
assert [x["raw"] for x in ag.log] == [raw_ok, raw_ok]
# 9) 고정 방식의 결정 후보: 지난 회의록과 다르면 past_ref 로 견준 줄을 받아 충돌 알림을 낸다 (예전에는 past_ref 를 안 넘겨 늘 막힘)
place = [{"seq": 7, "text": "지수: 그럼 장소는 2층 라운지로 바꿀게요."}, {"seq": 8, "text": "민지: 좋아요."}]
dboard = {"basedOnSeq": 8, "agendas": [{"agendaId": 2, "status": "DECIDED", "todos": [],
          "decisionPoints": [{"decisionPointId": 21, "status": "DECIDED", "decisionText": "장소를 2층 라운지로 바꾸기로 했어요.", "evidenceSeqs": [7, 8]}]}]}
hit = lambda q, k: [{"text": "장소를 「3층 대회의실」로 정하기로 했어요. (담당 지수)", "score": .52}]
conf = '{"decision":"알림","kind":"conflict","text":"지난 회의록에는 3층 대회의실인데 2층 라운지로 바뀌어 달라 보여요.","evidence_seqs":[7,8],"reason":"장소가 다름"%s}'
ag = Agent1(Seq([conf % ',"past_ref":"장소를 「3층 대회의실」로 정하기로 했어요. (담당 지수)"']), Toolbox({}, place, search_fn=hit), mode="fixed")
ag.step(dboard)
assert ag.log[0]["decision"] == "알림" and ag.tb.alerts[0]["kind"] == "conflict" and "3층" in ag.tb.alerts[0]["pastRef"], ag.log
ag = Agent1(Seq([conf % ""]), Toolbox({}, place, search_fn=hit), mode="fixed"); ag.step(dboard)
assert ag.log[0]["decision"] == "안 함" and "past_ref" in ag.log[0]["reason"] and not ag.tb.alerts, "견준 줄이 없으면 여전히 막는다"
ag = Agent1(Seq([conf % ',"past_ref":"장소는 1층 로비로 한다"']), Toolbox({}, place, search_fn=hit), mode="fixed"); ag.step(dboard)
assert not ag.tb.alerts, "검색에 없던 줄은 막는다"
print("① 시험 통과 (후보 키, 알림, 미래 줄 차단, 거짓 종료 차단, 보류·재판단, 고정 순서, 모델 답 원문, 고정 방식 충돌)")
