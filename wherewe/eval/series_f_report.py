"""시리즈 F 최종 결과 모으기 (docs/SERIES_F_EVAL.md 6~8절). 이미 돌린 결과 파일만 읽는다 (모델 호출 0).

  python -m wherewe.eval.series_f_report      → wherewe/eval/results/series_f/summary.json + 화면 출력

- 검색: out/retrieval/{team,own-v5,own-v6}/v6-final(.s1,.s2).json
- 답변: out/answer_rag_f/{team,meeting}/s{0,1,2}.json
- ①: wherewe/eval/inputs/review_server/a1_f/F*.s{k}.json 의 score (run_agent1.score, 공식 셈)
     + 참고 셈(결과를 본 뒤 정함): 충돌 정답의 근거를 "충돌 발언 + 그 충돌로 바뀐(또는 그대로 둔) 결정의 제안·확정 줄"로 넓힘
- ②: wherewe/eval/results/review_server_2/f_s0_S1.json, f_s12_S1.json
"""
import json
import pathlib

from wherewe.agents.run_agent1 import seq

ROOT = pathlib.Path(__file__).resolve().parents[2]
SYN = ROOT / "wherewe/data/synthetic"
OUT = ROOT / "wherewe/eval/results/series_f"
CATS = "POMVW"
RESOLVED_BY = {"CF01": "DF06", "CF02": "DF10", "CF03": "DF11", "CF05": "DF14"}   # 충돌 → 그 회의에서 바꾸거나 그대로 둔 결정 (라벨 resolved_at 과 같음)


def retrieval():
    out = {}
    metric = {"P": "hit5", "O": "hit5", "W": "hit5", "M": "all10", "V": "latest5"}
    for r in ("team", "own-v5", "own-v6"):
        rows = []
        for s in ("", ".s1", ".s2"):
            p = ROOT / f"out/retrieval/{r}/v6-final{s}.json"
            if p.exists():
                sm = json.loads(p.read_text())["summary"]
                rows.append({c: sm[c][m] for c, m in metric.items()} | {"P_hit1": sm["P"]["hit1"], "W_hit1": sm["W"]["hit1"]})
        out[r] = rows
    alias_p = ["V6P01", "V6P02", "V6P03", "V6P04", "V6P08"]
    trap_n = ["V6N01", "V6N02"]
    detail = {}
    for r in ("team", "own-v5", "own-v6"):
        for s in ("", ".s1", ".s2"):
            p = ROOT / f"out/retrieval/{r}/v6-final{s}.json"
            if not p.exists():
                continue
            rows = {x["id"]: x for x in json.loads(p.read_text())["rows"]}
            detail.setdefault(r, []).append({
                "aliasP_hit5": sum(bool(rows[q].get("hit5")) for q in alias_p),
                "trapN_top1": {q: str((rows[q].get("top") or [""])[0])[:70] for q in trap_n},
            })
    return {"byCategory": out, "alias": detail}


def answers():
    out = {}
    for meth in ("team", "meeting"):
        runs = []
        for s in (0, 1, 2):
            p = ROOT / f"out/answer_rag_f/{meth}/s{s}.json"
            if not p.exists():
                continue
            d = json.loads(p.read_text())
            sm = d["summary"]["all"] if "all" in d["summary"] else d["summary"]
            runs.append({"correct": sm["correct"], "none": sm["none_correct"], "evidence": sm["evidence"], "recall5": sm["recall5"],
                         "cause_search": sm["cause_search"], "cause_answer": sm["cause_answer"],
                         **{c: sm["by_category"][c]["correct"] for c in CATS}, "usd": d["llm"]["new_cost_usd"]})
        out[meth] = runs
    if len(out.get("team", [])) == 3 and len(out.get("meeting", [])) == 3:
        mean = lambda meth, k: sum(r[k] for r in out[meth]) / 3
        diff = {k: round(mean("meeting", k) - mean("team", k), 2) for k in ["correct", "none", *CATS]}
        lower = [k for k in ["none", *CATS] if diff[k] <= -1]
        out["criterion"] = {"meanDiff": diff, "lowerBy1OrMore": lower,
                            "switchDefault": diff["correct"] > 2 and not lower}
    return out


def assistant():
    runs = []
    for s in (0, 1, 2):
        tot = {"expected": 0, "alerted": 0, "timely": 0, "silentViolations": 0, "extra": 0, "alerts": 0, "usd": 0.0,
               "byType": {"conflict": [0, 0], "missing_owner_or_due": [0, 0]}, "ref_alerted": 0, "ref_conflict": [0, 0]}
        for m in ("F1", "F2", "F3", "F4"):
            p = ROOT / f"wherewe/eval/inputs/review_server/a1_f/{m}.s{s}.json"
            if not p.exists():
                continue
            d = json.loads(p.read_text())
            lab = json.loads((SYN / f"{m}.labels.json").read_text())
            sc = d["score"]
            kinds = {e["item"]: e["type"] for e in lab["expected_alerts"]["agent1"]}
            for e in sc["expected"]:
                tot["expected"] += 1
                tot["alerted"] += e["alerted"]
                tot["timely"] += e["timely"]
                tot["byType"][kinds[e["item"]]][0] += e["alerted"]
                tot["byType"][kinds[e["item"]]][1] += 1
            tot["silentViolations"] += len(sc["silentViolations"])
            tot["extra"] += len(sc["extra"])
            tot["alerts"] += len(d["alerts"]) if isinstance(d["alerts"], list) else d["alerts"]
            tot["usd"] += d["usage"]["costUSD"]
            # 참고 셈: 충돌 정답의 근거를 충돌 발언 + 그 결정의 제안·확정 줄로 넓힘 (결과를 본 뒤 정함)
            alerts = d["alerts"] if isinstance(d["alerts"], list) else []
            dec_ev = {x["id"]: {seq(u) for k in ("proposal", "confirm") for u in x["evidence"].get(k, [])} for x in lab["decisions"]}
            for c in lab["plants"]["conflict"]:
                wide = {seq(u) for u in c["utterances"]} | dec_ev.get(RESOLVED_BY.get(c["id"]), set())
                ok = any(a.get("kind") == "conflict" and set(a["evidenceSeqs"]) & wide for a in alerts)
                tot["ref_conflict"][0] += ok
                tot["ref_conflict"][1] += 1
        tot["usd"] = round(tot["usd"], 5)
        runs.append(tot)
    return runs


def review():
    out = []
    for name in ("f_s0_S1.json", "f_s12_S1.json"):
        p = ROOT / "wherewe/eval/results/review_server_2" / name
        if not p.exists():
            continue
        d = json.loads(p.read_text())
        for s in d["samples"]:
            rs = [r["score"] for r in d["results"] if r["sample"] == s]
            out.append({"sample": s, "found": sum(r["found"] for r in rs), "total": sum(r["total"] for r in rs),
                        "list": sum(r["listSize"] for r in rs), "correctStrict": sum(r["correctStrict"] for r in rs),
                        "duplicates": sum(r["duplicates"] for r in rs), "wrongCarry": sum(len(r["wrongCarry"]) for r in rs)})
        out[-1]["usdFile"] = d["costUSD"]
    return out


def main():
    rep = {"retrieval": retrieval(), "answers": answers(), "assistant": assistant(), "review": review()}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
