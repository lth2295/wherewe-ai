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
print("도구 층 시험 통과 (9개, 한도, 확정·공유 도구 없음, 알림 규칙, 인용 확인, 검토 목록)")
