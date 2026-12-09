"""① 충돌 막힘 다시 재기: 2차 원본과 다시 돌린 표본 3번의 ① 단계 숫자 (docs/ASSISTANT_CONFLICT_RECHECK.md). 0원."""
import json, sys, collections
MS = "C1 C2 C3 C4 D1 D2 D3 D4 E1 E2 E3 E4".split()
def stats(paths):
    r = collections.Counter(); calls = tin = tout = 0
    for m, p in paths:
        d = json.load(open(p)); lab = json.load(open(f"wherewe/data/synthetic/{m}.labels.json"))
        conf = {c["id"] for c in lab["plants"].get("conflict", [])}
        for e in d["score"]["expected"]:
            if e["item"] in conf: r["정답충돌"] += 1; r["찾음"] += e["alerted"]
        r["정답밖"] += len(d["score"]["extra"]); r["가만"] += len(d["score"]["silentViolations"])
        for a in d["alerts"]:
            if a["kind"] == "conflict":
                r["충돌알림_scan" if str(a.get("itemId", "")).startswith("scan@") else "충돌알림_결정후보"] += 1
        r["알림"] += len(d["alerts"])
        for e in d["log"]:
            rs = e.get("reason") or ""
            if "알림이 막힘" in rs:
                r["막힘_past_ref" if "past_ref" in rs else "막힘_기타"] += 1
        calls += d["llmCalls"]; tin += d["usage"]["input_tokens"]; tout += d["usage"]["output_tokens"]
    r["호출"] = calls; r["in"] = tin; r["out"] = tout; r["usd"] = round(tin*0.1/1e6 + tout*0.5/1e6, 4)
    return dict(r)
print("2차", stats([(m, f"wherewe/eval/inputs/review_server/a1_raw_2nd/{m}.json") for m in MS]))
for k in range(3):
    print(f"s{k} ", stats([(m, f"wherewe/eval/inputs/review_server/a1_recheck/{m}.s{k}.json") for m in MS]))
