"""② 마무리 확인 목록을 만들고 채점한다. 사용: python -m wherewe.agents.run_agent2 A3 [--provider echo|openai] [--past] [--a1 out/agent1/A3/fixed_past_scan_r1.json]
정답(개발용): 라벨의 plants 에서 기계적으로 뽑는다 — conflict, missing_owner_or_due, weak_evidence, carry_in(ongoing).
A6 만 라벨에 agent2_review_list 가 따로 있다. 이 기준은 A6 결과를 보기 전에 정했다.
"""
import argparse, json, os, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.agents.agent2 import review          # noqa: E402
from wherewe.agents.tools import Toolbox          # noqa: E402
from wherewe.agents.run_agent1 import HeuristicLLM, seq   # noqa: E402

SYN = ROOT / "wherewe/data/synthetic"
ORDER = ["A1", "A2", "A3", "A4", "A5", "A6", "B1", "B2", "B3", "B4", "C1", "C2", "C3", "C4", "D1", "D2", "D3", "D4", "E1", "E2", "E3", "E4",
         "F1", "F2", "F3", "F4", "G1", "G2", "G3", "G4", "H1", "H2", "H3", "H4"]


def wide_conflicts(meeting):
    """시리즈 G 부터 충돌 정답의 근거를 넓힌다 (docs/SERIES_G_EVAL.md 3절): 충돌 발언 + 그 충돌로 바뀐 결정의 제안·확정 줄."""
    return meeting[0] >= "G"


def conflict_evidence(lab, c, wide):
    ev = {seq(u) for u in c["utterances"]}
    if wide:
        dec = {d["id"]: d for d in lab.get("decisions", [])}.get(c.get("resolved_by"))
        if dec:
            ev |= {seq(u) for k in ("proposal", "confirm") for u in dec["evidence"].get(k, [])}
        elif c.get("resolved_at"):
            ev.add(seq(c["resolved_at"]))
    return ev


def expected(meeting):
    lab = json.load(open(SYN / f"{meeting}.labels.json", encoding="utf-8"))
    items = {a["id"]: {seq(e) for e in a["evidence"]} for a in lab["action_items"]}
    out = []
    for c in lab["plants"].get("conflict", []):
        out.append(("conflict", c["id"], conflict_evidence(lab, c, wide_conflicts(meeting))))
    for m in lab["plants"].get("missing_owner_or_due", []):
        out.append(("open_todo", m["item"], items.get(m["item"], set())))
    for w in lab["plants"].get("weak_evidence", []):
        out.append(("weak", w["id"], {seq(u) for u in w["utterances"]}))
    for c in lab.get("carry_in", []):
        if "ongoing" in c["resolution"]:
            out.append(("carry_over", c["item"], {seq(e) for e in c["evidence"]}))
    return out


def prev_minutes_path(meeting):
    i = ORDER.index(meeting)
    prev = [m for m in ORDER[:i] if m[0] == meeting[0]]
    return SYN / "minutes" / f"{prev[-1]}.minutes.json" if prev else None


def score(meeting, items):
    exp = expected(meeting)
    rows, used = [], set()
    for kind, iid, ev in exp:
        hit = [i for i, it in enumerate(items) if (it["kind"] == kind or kind in it.get("alsoKinds", ())) and (set(it["evidenceSeqs"]) & ev)]
        used |= set(hit)
        rows.append({"item": iid, "kind": kind, "found": bool(hit)})
    wrong = [{"kind": it["kind"], "target": it["target"][:50], "evidenceSeqs": it["evidenceSeqs"]} for i, it in enumerate(items) if i not in used]
    return {"expected": rows, "wrong": wrong, "listSize": len(items)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("meeting"); ap.add_argument("--provider", default="echo", choices=["echo", "openai"])
    ap.add_argument("--past", action="store_true"); ap.add_argument("--a1", default=None); ap.add_argument("--tag", default="")
    a = ap.parse_args()
    if a.provider == "openai":
        from wherewe.team_api import make_llm
        llm, tmo = make_llm(RAG_LLM_PROVIDER="openai")
    else:
        llm = type("Echo", (), {"generate": lambda s, sy, u, t: type("R", (), {"text": '{"conflicts": [], "items": []}'})()})()
    rows = [json.loads(l) for l in open(SYN / f"{a.meeting}.script.jsonl", encoding="utf-8") if '"speaker"' in l]
    utt = [{"seq": i + 1, "text": r["text"]} for i, r in enumerate(rows)]
    board = json.load(open(ROOT / f"out/replay/{a.meeting}/final_board.json", encoding="utf-8"))
    sf = None
    if a.past:
        from wherewe.agents.past_minutes import make_search_fn
        sf = make_search_fn(a.meeting)
    tb = Toolbox(board, utt, search_fn=sf)
    a1 = json.load(open(a.a1, encoding="utf-8")) if a.a1 else None
    res = review(tb, llm, a1=a1, prev_minutes=prev_minutes_path(a.meeting))
    sc = score(a.meeting, res["items"])
    out = ROOT / f"out/agent2/{a.meeting}"
    out.mkdir(parents=True, exist_ok=True)
    json.dump({"meeting": a.meeting, **res, "score": sc}, open(out / f"review{('_' + a.tag) if a.tag else ''}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    kinds = {}
    for it in res["items"]:
        kinds[it["kind"]] = kinds.get(it["kind"], 0) + 1
    print(f"{a.meeting} ②: 목록 {sc['listSize']}개 {kinds}, 모델 호출 {res['llmCalls']}번(실패 {res['modelErrors']})")
    print("정답 항목:", json.dumps(sc["expected"], ensure_ascii=False))
    print("정답 밖 항목:", len(sc["wrong"]), [(w["kind"], w["target"][:20]) for w in sc["wrong"][:6]])


if __name__ == "__main__":
    main()
