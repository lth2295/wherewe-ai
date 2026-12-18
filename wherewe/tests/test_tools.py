"""도구 층 시험. LLM·DB 없이 돈다. 실행: python wherewe/tests/test_tools.py"""
import json, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.agents.tools import Toolbox, Caps, TOOL_NAMES, AGENT1_TOOLS, AGENT2_TOOLS

syn = ROOT / "wherewe/data/synthetic"
rows = [json.loads(l) for l in open(syn / "A1.script.jsonl", encoding="utf-8") if '"speaker"' in l]
utt = [{"seq": i + 1, "text": r["text"]} for i, r in enumerate(rows)]
board = {"basedOnSeq": 77, "agendas": [{"agendaId": 2, "status": "DECIDED",
         "decisionPoints": [{"decisionPointId": 22, "status": "DECIDED", "decisionText": "모바일 앱 먼저", "evidenceSeqs": [49]}],
         "todos": [{"id": "t15", "task": "화면 흐름도 초안", "assigneeName": None, "dueText": "다음 주 금요일까지", "evidenceSeqs": [53]},
                   {"id": "t11", "task": "인터뷰 질문지", "assigneeName": None, "dueText": None, "evidenceSeqs": [57, 60]}]}]}
tb = Toolbox(board, utt, search_fn=lambda q, k: [{"text": "정원 기본값은 20명으로 한다"}], caps=Caps(agent1_per_candidate=6, agent2_total=4))

assert len(TOOL_NAMES) == 9 and set(AGENT1_TOOLS) | set(AGENT2_TOOLS) == set(TOOL_NAMES)
for banned in ("confirm", "share", "write_draft", "save_draft", "fill_blank"):
    assert banned not in TOOL_NAMES and not tb.call(banned)["ok"], "확정·공유·초안 도구는 없어야 한다"

tb.scope = "t11"
items = {i["id"]: i for i in tb.call("get_open_items")["items"]}
assert items["t11"]["missing"] == ["owner", "due"] and items["t15"]["missing"] == ["owner"]
assert tb.call("get_utterances", seqs=[60])["lines"][0]["seq"] == 60
assert not tb.call("get_utterances", seqs=[999])["ok"]
r = tb.call("emit_alert", kind="missing_owner_or_due", missing=["owner", "due"], text="인터뷰 질문지는 담당과 기한이 아직 안 나왔어요", evidence_seqs=[60], reason="담당·기한 발언 없음", item_id="t11")
assert r["ok"], r
# t11 에서 지금까지 4번(get_open_items, get_utterances×2, emit_alert). 2번 더 되고 7번째는 막힌다
assert tb.call("get_board")["ok"] and tb.call("get_board")["ok"]
assert not tb.call("get_board")["ok"], "후보당 한도(6) 초과는 막아야 한다"

tb.scope = "t15"
for text, why in [("담당은 민지입니다", "x"), ("이 안건은 확정됐어요", "x")]:
    assert not tb.call("emit_alert", kind="missing_owner_or_due", missing=["owner", "due"], text=text, evidence_seqs=[53], reason=why)["ok"], text
assert not tb.call("emit_alert", kind="conflict", text="다르게 나왔어요", evidence_seqs=[53], reason="x")["ok"]
tb.calls["t15"] = 0
assert not tb.call("emit_alert", kind="conflict", text="앞 회의와 달라 보여요", evidence_seqs=[53], reason="x")["ok"], "지난 회의록 근거 없는 충돌 금지"
assert not tb.call("emit_alert", kind="conflict", text="앞 회의와 달라 보여요", evidence_seqs=[53], reason="x", past_ref="찾지 않은 줄")["ok"], "검색에 안 나온 줄은 근거가 못 된다"
tb.call("search_past_minutes", query="정원")
assert tb.call("emit_alert", kind="conflict", text="앞 회의와 달라 보여요", evidence_seqs=[53], reason="x", past_ref="정원 기본값은 20명으로 한다")["ok"]
tb.scope = "t11"
tb.calls["t11"] = 0
assert not tb.call("emit_alert", kind="missing_owner_or_due", missing=["owner", "due"], text="또 알려요", evidence_seqs=[60], reason="r", item_id="t11")["ok"], "같은 항목 중복 알림 금지"
assert not tb.call("emit_alert", kind="missing_owner_or_due", missing=["owner", "due"], text="근거 없음", evidence_seqs=[], reason="r")["ok"]
assert tb.call("schedule_recheck", item_id="t15", after_seq=60, reason="담당이 나올 수 있어서")["ok"]
assert not tb.call("schedule_recheck", item_id="t15", after_seq=61, reason="중복")["ok"]

tb.scope = "agent2"
v = tb.call("verify_citation", claim="화면 흐름도 초안은 「다음 주 금요일」까지", evidence_seqs=[53])
assert v["ok"] and v["supported"], v
v = tb.call("verify_citation", claim="기한은 3일까지", evidence_seqs=[53])
assert v["ok"] and not v["supported"] and v["missing"] == ["3일"], v
assert not tb.call("save_review_list", items=[{"target": "t11"}])["ok"]
assert tb.call("save_review_list", items=[{"target": "t11", "why": "담당·기한 비어 있음", "evidenceSeqs": [60]}])["ok"]
assert not tb.call("get_board")["ok"], "②는 총 4번 한도"
# 담당·기한이 근거 줄에 이미 있으면 '비었다'는 알림은 코드가 막는다 (53번: "제가 그릴게요. 다음 주 금요일까지요")
tb = Toolbox(board, utt, names=["민지"])
tb.scope = "g"
e = lambda miss, ev: tb.call("emit_alert", kind="missing_owner_or_due", text="비어 있어요", evidence_seqs=ev, reason="r", item_id=f"g{miss}{ev}", missing=miss)
assert not e(["due"], [53])["ok"] and not e(["owner"], [53])["ok"], "이미 말해진 기한·담당"
assert e(["owner", "due"], [60])["ok"], "정말 비었으면 통과"
assert not tb.call("emit_alert", kind="missing_owner_or_due", text="비어 있어요", evidence_seqs=[60], reason="r", item_id="gx")["ok"], "missing 필수"

# 기한을 묻는 말의 '까지'는 기한이 아니다 (12-09, D1 24~26줄 모양). 수량·시간 범위·날짜를 넣어 묻는 '까지'는 그대로 막는다
from wherewe.agents.tools import due_word
assert due_word("언제까지 될까요?") is None and due_word("며칠까지 돼요?") is None and due_word("몇 시까지 해요?") is None
assert due_word("셀러는 24팀까지 받는 걸로 바꿀게요") == "까지", "수량의 '까지'는 그대로"
assert due_word("오후 2시부터 5시까지만 팔게요") == "까지", "시간 범위의 '까지'는 그대로"
assert due_word("금요일까지 될까요?") == "금요일", "날짜를 넣어 묻는 말은 그대로"
assert due_word("언제까지 될까요? 행사 전날까지요") == "까지", "묻는 말 뒤에 답한 기한은 그대로"
# 기한 낱말 뒤의 '부터'는 시작이다 (docs/ALERT_GUARD_SPEAKER.md, 시리즈 G 의 "금요일부터 받아야 해요")
assert due_word("주차 스티커 재발급 신청도 금요일부터 받아야 해요.") is None
assert due_word("12월 1일부터 신청 받아요") is None and due_word("다음 주부터 시작해요") is None
assert due_word("금요일부터 받고 다음 주 수요일까지 마감해요") == "다음 주", "'부터' 뒤에 다른 기한이 있으면 그대로"
assert due_word("금요일까지 해 주세요") == "금요일"

# (12-15, DUE_QUESTION.md 2절) "지금까지·현재까지"는 기한이 아니다. "오늘까지"·날짜 기한은 그대로
assert due_word("지금 현재까지도 정원에 한참 못 미치게 현원이 운영되고 있습니다. 다음에 규정을 조금 변경해서라도 조정하도록 하겠습니다") is None
assert due_word("지금까지 나온 아이디어가 랭킹 정도죠?") is None and due_word("아직까지 연락이 없어요") is None
assert due_word("오늘까지 보내 주세요") == "오늘" and due_word("금요일까지 할게요") == "금요일"
assert due_word("지금까지 한 것 정리해서 금요일까지 드릴게요") == "금요일", "다른 기한이 같이 있으면 그대로"
Q = [{"seq": i, "text": t} for i, t in enumerate(["", "위키 온보딩 페이지 틀은 제가 잡아 볼게요.", "언제까지 될까요?",
                                                  "다른 일이 좀 밀려 있어서 날짜는 지금 말씀드리기 어려워요.", "그럼 크로플은 평일 오후 2시부터 5시까지만 팔게요."], 0) if i]
tb = Toolbox({}, Q)
tb.scope = "q"
q = lambda ev, iid: tb.call("emit_alert", kind="missing_owner_or_due", text="기한이 비어 있어요", evidence_seqs=ev, reason="r", item_id=iid, missing=["due"])
assert q([1, 2, 3], "todo@1")["ok"], "기한을 물었는데 답이 없으면 기한 없음 알림이 나가야 한다"
r = q([4], "todo@4")
assert not r["ok"] and "'까지'" in r["error"], "시간 범위의 '까지'는 여전히 막는다"

# 이미 낸 알림과 같은 일은 다시 알리지 않는다 (12-09 겹침 줄이기: 보드 후보와 새 발언 읽기는 항목 이름이 달라 항목 중복 검사로는 못 막는다)
U = [{"seq": i, "text": t} for i, t in enumerate(["", "간식 주문해야 해요", "간식은 누가 하죠", "일단 올려 두고 정해요",
                                                  "포스터도 만들어야 해요", "장소는 2층 라운지로 바꿔요", "현수막도 필요해요",
                                                  "그건 누가 하죠", "배너 시안도 필요해요"], 0) if i]
tb = Toolbox({}, U, search_fn=lambda q, k: [{"text": "장소는 3층 대회의실로 한다"}, {"text": "정원은 30명으로 한다"}])
tb.scope = "c"; tb.call("search_past_minutes", query="장소", k=2)
m = lambda ev, iid, scope="todo": (setattr(tb, "scope", scope), tb.call("emit_alert", kind="missing_owner_or_due", text="담당이 비어 있어요",
                                    evidence_seqs=ev, reason="r", item_id=iid, missing=["owner"]))[1]
c = lambda ev, iid, ref: tb.call("emit_alert", kind="conflict", text="지난 회의록과 달라 보여요", evidence_seqs=ev, reason="r", item_id=iid, past_ref=ref)
assert m([1, 2], "todo@1")["ok"]
r = m([2], "scan@1", "scan@1")
assert not r["ok"] and "같은 줄" in r["error"], "근거 줄이 겹치는 같은 종류 알림은 막는다"
assert m([4], "todo@4")["ok"], "겹치지 않으면 통과"
tb.scope = "c"
assert c([5], "dp@5", "장소는 3층 대회의실로 한다")["ok"]
assert not c([5], "scan@1", "장소는 3층 대회의실로 한다")["ok"], "같은 줄 충돌 다시 금지"
r = c([3], "scan@1", "장소는 3층 대회의실로 한다")
assert not r["ok"] and "같은 지난 회의록 줄" in r["error"], "같은 지난 결정과의 충돌은 한 번만"
tb.call("search_past_minutes", query="정원", k=2)
assert c([3], "dp@9", "정원은 30명으로 한다")["ok"], "다른 지난 결정과의 충돌은 따로 알린다"
assert m([6], "scan@1", "scan@1")["ok"]
r = m([7], "scan@7", "scan@7")
assert not r["ok"] and "앞 줄의 일을 가리켜요" in r["error"], "'그건'으로 시작하는 줄의 바로 앞 줄에 같은 종류 알림이 있으면 막는다 (SCAN_ALERT_NOISE.md 규칙 B)"
assert m([8], "scan@7", "scan@7")["ok"], "'그건' 없이 이웃한 줄은 막지 않는다 (위치만 보는 창 경계 규칙은 처음 보는 회의에서 진짜 할 일을 지워 넣지 않음)"
assert len(tb.alerts) == 6, tb.alerts

# 창 첫 줄이 담당 미룸 말("맡을 사람은 …")이면 앞 줄 알림과 같은 할 일 (ALERT_OWNER_DEFER_DUP.md 규칙 C, 시리즈 H 창 경계 겹침)
U2 = [{"seq": i, "text": t} for i, t in enumerate(["", "이안: 대관 연장 신청해야 해요", "찬우: 그건 누가 해요?",
                                                   "이안: 맡을 사람은 정해지는 대로 단톡방에 올릴게요.", "보람: 조끼도 맞춰야 해요",
                                                   "이안: 아직 맡을 사람이 없네요.", "하율: 담당자 명단도 새로 만들어야 해요"], 0) if i]
tb2 = Toolbox({}, U2)
m2 = lambda ev, iid, miss=("owner",): (setattr(tb2, "scope", iid), tb2.call("emit_alert", kind="missing_owner_or_due", text="담당이 비어 있어요",
                                       evidence_seqs=ev, reason="r", item_id=iid, missing=list(miss)))[1]
assert m2([1, 2], "scan@1")["ok"]
r = m2([3], "scan@3", ("due",))
assert not r["ok"] and "앞 줄의 일을 가리켜요" in r["error"], "담당 미룸 말로 시작하는 줄의 바로 앞 줄에 같은 종류 알림이 있으면 막는다 (빈 칸이 달라도)"
assert m2([5], "scan@5")["ok"], "바로 앞 줄(4)에 알림이 없으면 담당 미룸 말이어도 막지 않는다"
assert m2([6], "scan@6")["ok"], "'담당자 명단도 …'처럼 '담당자' 뒤에 은·는·가가 없으면 할 일이라 바로 앞 줄에 알림이 있어도 막지 않는다"
import wherewe.agents.tools as T
tb3 = Toolbox({}, U2); T.OWNER_DEFER_RULE = False
tb3.scope = "a"; tb3.call("emit_alert", kind="missing_owner_or_due", text="담당이 비어 있어요", evidence_seqs=[1, 2], reason="r", item_id="scan@1", missing=["owner"])
tb3.scope = "b"
assert tb3.call("emit_alert", kind="missing_owner_or_due", text="기한이 비어 있어요", evidence_seqs=[3], reason="r", item_id="scan@3", missing=["due"])["ok"], "규칙 C 를 끄면 고치기 전처럼 통과"
T.OWNER_DEFER_RULE = True
print("도구 층 시험 통과 (9개, 한도, 확정·공유 도구 없음, 알림 규칙, 인용 확인, 검토 목록, 알림 겹침, 기한 묻는 말, 담당 미룸 창 경계)")

# 근거의 고유어 수 + 단위는 숫자 + 단위로도 읽는다 (CITATION_NUMBER_WORDS.md). P4 ② 확인 목록 잡음 사례
from wherewe.agents.tools import unsupported_tokens
blob = "준호: 상품 예산은 견적 두 곳 중 한 곳만 왔어요. 이번 주 안에 나머지도 받을게요."
assert unsupported_tokens("견적은 「두 곳」 중 「한 곳」만 왔고 (2곳 중 1곳)", blob)[1] == []
assert unsupported_tokens("견적 3곳 중 1곳", blob)[1] == ["3곳"], "근거에 없는 수는 그대로 막는다"
assert unsupported_tokens("30명까지", "민지: 서른 명까지 들어가요")[1] == []
assert unsupported_tokens("20명까지", "민지: 서른 명까지 들어가요")[1] == ["20명"]
assert unsupported_tokens("23명", "스물세 명이 왔어요")[1] == [] and unsupported_tokens("12개", "열두 개")[1] == []
assert unsupported_tokens("2곳", "두세 곳 알아볼게요")[1] == ["2곳"], "어림수는 읽지 않는다"
assert unsupported_tokens("3번", "주세요")[1] == ["3번"], "낱말 속 글자는 수가 아니다"

# 결정을 되풀이한 팀 보드 할 일의 빈 담당·기한 알림은 막는다 (REVIEW_DECISION_NOISE.md). 규칙은 화면 repeatsDecision(#34)과 같다
from wherewe.agents.tools import repeats_decision
ag = {"decisionPoints": [{"status": "DECIDED", "decisionText": "장소를 2층 라운지로 바꾸기로 했어요.", "evidenceSeqs": [7]},
                         {"status": "DECIDED", "decisionText": "발송 빈도는 주 2회로 한다", "evidenceSeqs": [2, 3]},
                         {"status": "PROPOSED", "decisionText": "온보딩 기간을 6주로 늘린다", "evidenceSeqs": [5]}],
      "todos": [{"task": "장소를 「2층」 라운지로 바꾸기로 했어요.", "evidenceSeqs": [7]},
                {"task": "주 2회 발송 반응 공유", "evidenceSeqs": [3]},
                {"task": "온보딩 기간을 6주로 늘리기", "evidenceSeqs": [5]},
                {"task": "장소를 2층 라운지로 바꾸기", "evidenceSeqs": [7, 8]}]}
assert repeats_decision(ag["todos"][0], ag), "결정을 그대로 다시 적은 할 일"
assert not repeats_decision(ag["todos"][1], ag), "결정 값 + 새 행동(데모, 0.38)은 진짜 할 일"
assert not repeats_decision(ag["todos"][2], ag), "정해지지 않은 결정은 보지 않는다"
assert not repeats_decision(ag["todos"][3], ag), "근거 줄이 결정 밖으로 나가면 되풀이로 보지 않는다"
lines = [{"seq": i, "text": "준호: 좋아요."} for i in range(1, 10)]
tb = Toolbox({"agendas": [ag]}, lines)
r = tb.emit_alert("missing_owner_or_due", "장소 바꾸기 기한이 비어 있어요", [7], "기한 없음", item_id="todo@7", missing=["due"])
assert not r["ok"] and "결정을 되풀이" in r["error"], r
assert tb.emit_alert("missing_owner_or_due", "반응 공유 담당이 비어 있어요", [3], "담당 없음", item_id="todo@3", missing=["owner"])["ok"]
assert tb.emit_alert("missing_owner_or_due", "장소 바꾸기 기한이 비어 있어요", [7], "기한 없음", item_id="scan@7", missing=["due"])["ok"], \
    "새 발언 읽기 알림은 보드 할 일이 없어 이 규칙의 대상이 아니다"
print("결정 되풀이 할 일 알림 막기 시험 통과")

# 새 발언 읽기 알림의 근거 줄이 모두 정해진 결정의 근거 줄이고, 진짜 할 일(결정 되풀이가 아닌 보드 할 일)이 그 줄을 안 쓰면 막는다 (SCAN_ALERT_NOISE.md 규칙 A)
ag = {"decisionPoints": [{"status": "DECIDED", "decisionText": "장소는 3층 대회의실로 정했어요.", "evidenceSeqs": [5, 6]},
                         {"status": "DECIDED", "decisionText": "발송 빈도는 주 2회로 한다", "evidenceSeqs": [8]},
                         {"status": "PROPOSED", "decisionText": "간식은 행사 전날 받는다", "evidenceSeqs": [10]}],
      "todos": [{"task": "장소는 3층 대회의실로 하기로 했어요.", "evidenceSeqs": [6]},          # 결정 되풀이
                {"task": "주 2회 발송 반응 공유", "evidenceSeqs": [8]}]}                       # 결정 줄에 붙은 진짜 할 일
tb = Toolbox({"agendas": [ag]}, [{"seq": i, "text": "지수: 그럼 그렇게 할게요."} for i in range(1, 12)])
al = lambda ev, iid: tb.emit_alert("missing_owner_or_due", "기한이 비어 있어요", ev, "기한 없음", item_id=iid, missing=["due"])
r = al([6], "scan@6")
assert not r["ok"] and "정해진 결정을 말한 줄" in r["error"], "E2E 6차 회의 1 scan@6: 결정을 말한 줄"
assert al([8], "scan@8")["ok"], "결정 줄에 진짜 할 일이 있으면 막지 않는다"
assert al([10], "scan@10")["ok"], "정해지지 않은 결정은 보지 않는다"
assert al([6, 7], "scan@7")["ok"], "근거 줄이 결정 밖으로 나가면 막지 않는다"
assert not tb.scan_on_decision("todo@6", [6]) and not tb.scan_on_decision("dp@1", [6]), "보드 후보는 이 규칙의 대상이 아니다 (글 겹침으로 가름)"
print("새 발언 읽기 알림 잡음 막기 시험 통과 (결정을 말한 줄, 창 경계의 '그건')")

# ---- (12-15, docs/REPLY_OWNER.md) 요청에 다른 사람이 '예, 알겠습니다'로 답하면 그 사람이 담당 ----
from wherewe.agents.tools import reply_owner, speaker_and_text
from wherewe.agents.agent1 import _reply_hint
RU = [{"seq": 1, "text": "나 위원: 원본 파일을 확인해 보셔서 보고를 한번 해 주셨으면 좋겠습니다."},
      {"seq": 2, "text": "정책기획관: 예, 알겠습니다."},
      {"seq": 3, "text": "나 위원: 성과포인트도 조금 챙겨주셨으면 좋겠습니다."},
      {"seq": 4, "text": "나 위원: 예, 제가 다시 말씀드리겠습니다."},
      {"seq": 5, "text": "정책기획관: 예, 성과포인, 예, 알겠습니다. 그렇게 하도록 하겠습니다."},
      {"seq": 6, "text": "지수: 간식도 주문해야 해요."}, {"seq": 7, "text": "민지: 네."},
      {"seq": 8, "speaker": "태화", "text": "수동 확인 버튼은 준호님이 구현해주세요."}, {"seq": 9, "speaker": "준호", "text": "네, 알겠어요."}]
assert speaker_and_text(RU[0]) == ("나 위원", "원본 파일을 확인해 보셔서 보고를 한번 해 주셨으면 좋겠습니다.")
assert reply_owner(RU, [1])[:2] == ("정책기획관", 2), "같은 창 안의 답"
assert reply_owner(RU, [3])[:2] == ("정책기획관", 5), "두 줄 안의 답 (같은 화자의 '제가'는 답이 아님)"
assert reply_owner(RU, [6]) is None, "요청이 아니고 수락 말도 아닌 '네.'"
assert reply_owner(RU, [8])[:2] == ("준호", 9) and reply_owner(RU, [2]) is None
assert _reply_hint(RU, RU[2:4]).count("→") == 1 and "5줄 정책기획관" in _reply_hint(RU, RU[2:4]), "창(3~4줄) 뒤에 들어온 5줄 답도 본다"
assert _reply_hint(RU, RU[5:7]) == "", "답한 사람이 없으면 입력이 그대로"
tbr = Toolbox({"agendas": []}, RU)
tbr.now_seq = 2
r = tbr.call("emit_alert", kind="missing_owner_or_due", missing=["owner", "due"], text="원본 파일 확인 담당과 기한이 없어요", evidence_seqs=[1, 2], reason="x", item_id="scan@1")
assert not r["ok"] and "정책기획관" in r["error"], r
assert tbr.call("emit_alert", kind="missing_owner_or_due", missing=["due"], text="원본 파일 확인의 기한이 없어요", evidence_seqs=[1, 2], reason="x", item_id="scan@1")["ok"], "기한만 비었으면 지난다"
# 창(3~4줄) 뒤의 답 줄(5줄)을 근거로 적어도 '없는 줄'로 막히지 않는다
from wherewe.agents.agent1 import Agent1


class _Two:
    model = "two"
    def __init__(self): self.n = 0
    def generate(self, system, user, timeout_s):
        from shared.llm import Reply
        self.n += 1
        if self.n == 1:
            return Reply('{"claims": [{"seq": 3, "kind": "task"}]}', input_tokens=1, output_tokens=1)
        return Reply('{"alerts": [{"kind": "missing_owner_or_due", "text": "성과포인트 챙기기의 기한이 없어요", "evidence_seqs": [3, 5], '
                     '"reason": "기한 없음", "item_id": "scan@3", "missing": ["due"]}]}', input_tokens=1, output_tokens=1)


tbw = Toolbox({"agendas": []}, RU)
Agent1(_Two(), tbw, mode="fixed").scan(RU[2:4], {"agendas": []})
assert [a["evidenceSeqs"] for a in tbw.alerts] == [[3, 5]], tbw.alerts
print("답한 사람 담당 시험 통과 (같은 창·다음 줄 답, 같은 화자·'네.' 제외, 판단 입력, 알림 막기)")

# 담당·기한 검사는 말 부분만 본다: 줄 앞 "이름: " 은 말한 사람이지 담당이 아니다 (ALERT_GUARD_SPEAKER.md)
from wherewe.agents.tools import Toolbox as _TB
_g = [{"seq": 1, "text": "세아: 할 일 정리할게요. 결로 생긴 곳도 사진 찍어서 정리해 둬야 해요."},
      {"seq": 2, "text": "세아: 누가 언제 할지는 다음에 정해요."},
      {"seq": 3, "text": "세아: 결로 사진은 경민 씨가 맡아 주세요."},
      {"seq": 4, "text": "세아: 주차 스티커 재발급 신청도 금요일부터 받아야 해요."}]
_tb = _TB({"agendas": []}, _g, names=["세아", "동하", "유진", "경민"])
_tb.now_seq = 4
assert _tb.emit_alert("missing_owner_or_due", "결로 사진 정리의 담당·기한이 비어 있어요", [1, 2], "다음에 정한다고 함",
                      item_id="scan@1", missing=["owner", "due"])["ok"], "말한 사람 이름만 있는 줄은 담당이 아니다"
_r = _tb.emit_alert("missing_owner_or_due", "결로 사진 담당이 비어 있어요", [3], "담당 없음", item_id="scan@3", missing=["owner"])
assert not _r["ok"] and "담당이 이미" in _r["error"], ("말 안에 이름이 있으면 그대로 막는다", _r)
assert _tb.emit_alert("missing_owner_or_due", "스티커 재발급 담당·기한이 비어 있어요", [4], "담당·기한 없음",
                      item_id="scan@4", missing=["owner", "due"])["ok"], "'금요일부터'는 기한이 아니다"
print("알림 도구 말한 사람 이름·'부터' 시험 통과")

# 근거의 두 자리 연도 '22년'은 '2022년'으로도 읽는다 (긴 실제 회의, docs/LONG_MEETING_ASK.md)
from wherewe.agents.tools import unsupported_tokens as _ut
assert _ut("2022년에 시위가 있었어요", "22년 이전에 노조에서 집회와 시위가 있었고")[1] == []
assert _ut("23년도에 개편했어요", "23년도에 전반적인 호봉 개편")[1] == []
assert _ut("2021년에 시위가 있었어요", "22년 이전에 노조에서 시위")[1] == ["2021년"], "다른 해는 그대로 막는다"
assert _ut("2022년", "1.22년 계획")[1] == ["2022년"], "소수 뒤 두 자리는 연도로 읽지 않는다"
print("두 자리 연도 시험 통과")
