"""답한 사람을 담당으로 (docs/REPLY_OWNER.md 3절): 새 발언 읽기 창 다섯 개를 고치기 전·뒤 입력으로 진짜 모델에 표본 셋씩 다시 돌린다. 요금 발생 (승인 뒤).

  python -m wherewe.eval.reply_owner_check            → wherewe/eval/results/reply_owner_check.json

- 고치기 전: 판단 입력의 [답한 사람] 칸과 emit_alert 의 답한 사람 검사를 끈다. 고친 뒤: 지금 코드 그대로.
- 실제 회의 창은 그 회의의 마지막 보드(개발 DB 회의 21)에서 창 시작 줄 이후를 근거로 하는 할 일·결정을 뺀 보드를 쓴다.
  실제 실행에서 이 창들은 보드가 그 줄을 읽기 전에 읽혔다(45초 상한). 마지막 보드를 그대로 주면 두 할 일이 이미 보드에 있어
  모델이 알리지 않는다(처음 돌린 것, rows 의 "마지막 보드"). 보드 기록은 마지막 것만 남아 이렇게 되살렸다.
- 가상 창은 평가에 쓴 마지막 보드(inputs/review_server/boards)와 대본(화자 칸 있음)을 쓴다.
"""
import json
import os
import pathlib

from wherewe.agents import agent1 as A1
from wherewe.agents import tools as T
from wherewe.agents.agent1 import Agent1
from wherewe.agents.tools import Toolbox

ROOT = pathlib.Path(__file__).resolve().parents[2]
SYN = ROOT / "wherewe/data/synthetic"
OUT = ROOT / "wherewe/eval/results/reply_owner_check.json"
BOARD21 = ROOT / "wherewe/eval/results/real_changwon/final_board.json"


class Counting:
    def __init__(self, llm):
        self.llm, self.calls, self.input_tokens, self.output_tokens = llm, 0, 0, 0
        self.model = getattr(llm, "model", None)

    def generate(self, system, user, timeout_s):
        r = self.llm.generate(system, user, timeout_s)
        self.calls += 1
        self.input_tokens += getattr(r, "input_tokens", 0) or 0
        self.output_tokens += getattr(r, "output_tokens", 0) or 0
        return r


def before(board, start):
    """창 시작 줄부터를 근거로 하는 할 일·결정을 뺀 보드 (보드가 아직 그 창을 읽기 전)."""
    import copy
    b = copy.deepcopy(board)
    for a in b.get("agendas", []):
        a["todos"] = [t for t in a.get("todos", []) if max(t.get("evidenceSeqs") or [0]) < start]
        a["decisionPoints"] = [d for d in a.get("decisionPoints", []) if max(d.get("evidenceSeqs") or [0]) < start]
    b["basedOnSeq"] = start - 1
    return b


def windows():
    real = json.loads((ROOT / "wherewe/data/real/changwon_20240613.json").read_text())["meetings"][0]["lines"]
    utt = [{"seq": i + 1, "text": t} for i, (_, t) in enumerate(real)]
    b21 = json.loads(BOARD21.read_text())
    out = [("실제 25~30", utt, before(b21, 25), 25), ("실제 31~36", utt, before(b21, 31), 31)]
    for m, start in (("A5", 25), ("B1", 25), ("D1", 19)):
        u = [{"seq": i + 1, "text": d["text"], "speaker": d["speaker"]}
             for i, d in enumerate(map(json.loads, open(SYN / f"{m}.script.jsonl", encoding="utf-8")))]
        out.append((f"{m} {start}~{start + 5}", u, json.loads((ROOT / f"wherewe/eval/inputs/review_server/boards/{m}.json").read_text()), start))
    return out


def run_once(llm, utt, board, start, fixed):
    tb = Toolbox(board, utt)
    agent = Agent1(llm, tb, mode="fixed", timeout_s=40.0)
    win = [u for u in utt if start <= u["seq"] < start + 6]
    saved = (A1._reply_hint, T.reply_owner)
    if not fixed:
        A1._reply_hint, T.reply_owner = (lambda *a: ""), (lambda *a: None)
    try:
        agent.scan(win, board)
    finally:
        A1._reply_hint, T.reply_owner = saved
    last = agent.log[-1]
    return {"alerts": [{k: a.get(k) for k in ("kind", "missing", "text", "evidenceSeqs")} for a in tb.alerts],
            "decision": last.get("decision"), "reason": last.get("reason"), "raw": last.get("raw")}


def main():
    from wherewe.team_api import make_llm
    base, _ = make_llm(RAG_LLM_PROVIDER="openai")
    llm = Counting(base)
    old = json.loads(OUT.read_text())["rows"] if OUT.exists() else []
    rows = [{**r, "board": "마지막 보드"} for r in old if r["window"].startswith("실제") and "board" not in r] + \
           [r for r in old if not r["window"].startswith("실제") or r.get("board") == "마지막 보드"]
    only_real = os.environ.get("ONLY_REAL") == "1"          # 실제 창만 다시 (보드를 되살린 뒤)
    for name, utt, board, start in windows():
        if only_real and not name.startswith("실제"):
            continue
        for fixed in (False, True):
            for s in (0, 1, 2):
                r = run_once(llm, utt, board, start, fixed)
                rows.append({"window": name, "version": "고친 뒤" if fixed else "고치기 전", "sample": s, **r})
                print(name, "고친 뒤" if fixed else "고치기 전", s, [(a["kind"], a["missing"], a["evidenceSeqs"]) for a in r["alerts"]], r["reason"][:60])
    cost = round(llm.input_tokens * 0.10 / 1e6 + llm.output_tokens * 0.50 / 1e6, 5)
    prev = json.loads(OUT.read_text()) if OUT.exists() and only_real else {"calls": 0, "input": 0, "output": 0, "usd": 0}
    llm.calls += prev["calls"]; llm.input_tokens += prev["input"]; llm.output_tokens += prev["output"]
    cost = round(llm.input_tokens * 0.10 / 1e6 + llm.output_tokens * 0.50 / 1e6, 5)
    OUT.write_text(json.dumps({"calls": llm.calls, "input": llm.input_tokens, "output": llm.output_tokens, "usd": cost, "rows": rows},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("호출", llm.calls, "비용", cost, "→", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
