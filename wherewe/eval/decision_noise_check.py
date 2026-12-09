"""① 이 결정을 되풀이한 보드 할 일에 낸 빈 담당·기한 알림을 막은 효과를 받아 둔 ① 결과로 잰다. 모델 호출 없음(0원).
기준: wherewe/docs/REVIEW_DECISION_NOISE.md (가설 N3·N4)
사용: python wherewe/eval/decision_noise_check.py            (E2E 는 RAG_DATABASE_URL 이 개발 DB 일 때만 함께 잰다)
- 고정 방식은 판단마다 따로 모델을 부르고 이미 낸 알림을 다음 판단 입력에 넣지 않아서, 알림 하나를 막아도 다른 판단의 모델 답은 같다.
- 전·후 모두 지금의 겹침 규칙(#35)을 지난 알림으로 센다 (A~B a1/ 와 a1_recheck 는 겹침 줄이기 전에 만든 결과).
- 막힌 알림 때문에 겹침 규칙(#35)에 걸렸던 원문 알림이 판단 기록(log)에 있으면 풀어서 그 줄 번호 자리에 끼운다 (due_question_check.py 와 같은 방법).
- 보드는 마지막 보드로 본다. 회의 중의 보드와 할 일 글이 다를 수 있다 (한계, 문서 5절).
"""
import glob
import json
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.agents.run_agent1 import score
from wherewe.agents.tools import Toolbox
from wherewe.eval.due_question_check import dedup, raw_alerts

INP = ROOT / "wherewe/eval/inputs/review_server"
OUT = ROOT / "wherewe/eval/results/decision_noise_check.json"
DUP = re.compile(r"같은 줄에 같은 종류 알림을 이미 냈어요 \(알림 (\d+)\)")


def apply(d, board):
    tb = Toolbox(board, [])
    alerts = d["alerts"]
    gone = [i for i, a in enumerate(alerts) if a["kind"] == "missing_owner_or_due" and tb.echo_todo(a.get("itemId"))]
    kept = [a for i, a in enumerate(alerts) if i not in gone]
    released = []
    for e in d.get("log") or []:                     # 막힌 알림 때문에 겹침으로 막혔던 원문 알림
        m = DUP.search(e.get("reason") or "")
        if not m or int(m.group(1)) not in gone:
            continue
        for a in raw_alerts(e):
            rec = {"kind": a.get("kind"), "text": a.get("text", ""), "evidenceSeqs": sorted(set(a.get("evidence_seqs") or [])),
                   "itemId": a.get("item_id") or e["key"], "pastRef": a.get("past_ref"), "missing": a.get("missing"), "atSeq": e["atSeq"]}
            if not (rec["kind"] == "missing_owner_or_due" and tb.echo_todo(rec["itemId"])):
                released.append(rec)
    merged = list(kept)
    for r in released:                               # 원래 순서는 그대로 두고 줄 번호가 같거나 앞선 마지막 알림 뒤에 끼운다
        pos = max((i + 1 for i, a in enumerate(merged) if a["atSeq"] <= r["atSeq"]), default=0)
        merged.insert(pos, r)
    after = dedup(merged)
    return [alerts[i] for i in gone], [r for r in released if r in after], after


def summ(m, alerts):
    s = score(m, alerts)
    return {"hit": sum(e["alerted"] for e in s["expected"]), "expected": len(s["expected"]), "extra": len(s["extra"]),
            "silent": len(s["silentViolations"]), "hitItems": sorted(e["item"] for e in s["expected"] if e["alerted"])}


def run_set(name, files):
    rows, tot = [], {"before": {"hit": 0, "expected": 0, "extra": 0, "silent": 0, "alerts": 0},
                     "after": {"hit": 0, "expected": 0, "extra": 0, "silent": 0, "alerts": 0}, "gone": 0, "released": 0}
    for f in files:
        d = json.load(open(f, encoding="utf-8"))
        m = d["meeting"]
        board = json.load(open(INP / f"boards/{m}.json", encoding="utf-8"))
        gone, rel, after = apply(d, board)
        before = dedup(d["alerts"])                  # 이 ① 결과는 겹침 줄이기(#35) 전 것이 있어, 전·후 모두 지금 겹침 규칙을 지난 알림으로 잰다
        b, a = summ(m, before), summ(m, after)
        lost = sorted(set(b["hitItems"]) - set(a["hitItems"]))
        for k, v in (("before", b), ("after", a)):
            for x in ("hit", "expected", "extra", "silent"):
                tot[k][x] += v[x]
        tot["before"]["alerts"] += len(before); tot["after"]["alerts"] += len(after)
        tot["gone"] += len([g for g in gone if g in before]); tot["released"] += len(rel)
        rows.append({"file": pathlib.Path(f).name, "meeting": m, "before": b, "after": a, "lost": lost,
                     "gone": [{"itemId": g.get("itemId"), "text": g["text"], "evidenceSeqs": g["evidenceSeqs"], "afterDedup": g in before} for g in gone],
                     "released": [{"itemId": r["itemId"], "text": r["text"]} for r in rel]})
    print(f"{name}: 알림 {tot['before']['alerts']} → {tot['after']['alerts']} (막힘 {tot['gone']}, 풀려남 {tot['released']}), "
          f"정답 {tot['before']['hit']} → {tot['after']['hit']}/{tot['before']['expected']}, 정답 밖 {tot['before']['extra']} → {tot['after']['extra']}, "
          f"알리면 안 되는 것 {tot['before']['silent']} → {tot['after']['silent']}, 잃은 정답 {[ (r['file'], r['lost']) for r in rows if r['lost']]}")
    return {"total": tot, "meetings": rows}


def e2e():
    """E2E 3~5차 (개발 DB 회의 5~10) 알림을 그 회의의 마지막 보드에 대 본다."""
    url = os.environ.get("RAG_DATABASE_URL", "")
    if not url or url.rstrip("/").endswith("test"):
        return None
    import psycopg
    from wherewe.api import store
    out = []
    with psycopg.connect(url) as conn:
        for run, path in (("3차", "e2e_real_3"), ("4차", "e2e_real_4"), ("5차", "e2e_real_5")):
            p = ROOT / f"wherewe/eval/results/{path}/alerts.json"
            if not p.exists():
                continue
            by_meeting = json.load(open(p, encoding="utf-8"))
            by_meeting = by_meeting.get("alerts", by_meeting)          # 3차 파일만 {"source", "alerts": {회의: [...]}} 모양
            for mid, alerts in by_meeting.items():
                b = store.get_board(conn, int(mid), "agenda_board")
                tb = Toolbox(b["payload"] if b else {}, [])
                for a in alerts:
                    out.append({"run": run, "meeting": int(mid), "itemId": a.get("itemId"), "text": a.get("text"),
                                "blocked": a.get("kind") == "missing_owner_or_due" and tb.echo_todo(a.get("itemId"))})
    return out


def main():
    res = {"note": "모델 호출 0번. 기준 wherewe/docs/REVIEW_DECISION_NOISE.md",
           "A~B": run_set("A~B (a1/, 한 번)", sorted(glob.glob(str(INP / "a1/[AB]*.json"))))}
    for s in (0, 1, 2):
        res[f"C~E s{s}"] = run_set(f"C~E s{s} (a1_recheck)", sorted(glob.glob(str(INP / f"a1_recheck/*.s{s}.json"))))
    ee = e2e()
    if ee is not None:
        res["e2e"] = ee
        for r in ee:
            print("E2E", r["run"], r["meeting"], r["itemId"], "막힘" if r["blocked"] else "-", (r["text"] or "")[:50])
    json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
