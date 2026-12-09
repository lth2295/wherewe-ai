"""새 발언 읽기(scan@) 알림 잡음 막기(규칙 A·B)의 효과를 받아 둔 ① 결과로 잰다. 모델 호출 없음(0원).
기준: wherewe/docs/SCAN_ALERT_NOISE.md
사용: python wherewe/eval/scan_noise_check.py design     # 규칙을 정할 때 본 자료 (C~E, E2E 3~6차. E2E 는 RAG_DATABASE_URL 이 개발 DB 일 때만)
      python wherewe/eval/scan_noise_check.py holdout    # 규칙을 커밋한 뒤에만 여는 자료 (A~B)
- 받아 둔 ① 결과는 겹침 줄이기(#35) 전에 만든 것이라 겹친 알림도 들어 있다. 그래서 알림을 원래 순서대로 다시 넣으며
  emit_alert 와 같은 순서로 검사한다: 결정 되풀이(#44) → 규칙 A → 규칙 B → 같은 일 겹침(#35). 전·후는 규칙 A·B 만 다르다.
- 보드는 마지막 보드로 본다(회의 중 보드와 다를 수 있다, 한계).
"""
import glob
import json
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.agents.run_agent1 import SYN, score
from wherewe.agents.tools import Toolbox

INP = ROOT / "wherewe/eval/inputs/review_server"
OUT = ROOT / "wherewe/eval/results/scan_noise_check_{}.json"
E2E_RUNS = (("3차", "e2e_real_3"), ("4차", "e2e_real_4"), ("5차", "e2e_real_5"), ("6차", "e2e_real_6"))


def utterances(meeting):
    rows = [json.loads(line) for line in open(SYN / f"{meeting}.script.jsonl", encoding="utf-8") if '"speaker"' in line]
    return [{"seq": i + 1, "text": r["text"]} for i, r in enumerate(rows)]


def replay(alerts, board, utt, rules=True):
    """알림을 원래 순서대로 다시 넣는다. 돌려주는 것: (남은 알림, 규칙 A 로 막힌 것, 규칙 B 로 막힌 것)."""
    tb = Toolbox(board, utt)
    kept, by_a, by_b = [], [], []
    for a in alerts:
        mo = a["kind"] == "missing_owner_or_due"
        if mo and tb.echo_todo(a.get("itemId")):
            continue
        if rules and mo and tb.scan_on_decision(a.get("itemId"), a["evidenceSeqs"]):
            by_a.append(a); continue
        if rules and mo and tb.refers_back(a["kind"], a["evidenceSeqs"]) is not None:
            by_b.append(a); continue
        if tb._same_as_earlier(a["kind"], a["evidenceSeqs"], a.get("pastRef")):
            continue
        kept.append(a); tb.alerts.append(a)
    return kept, by_a, by_b


def summ(m, alerts):
    s = score(m, alerts)
    extra = {x["text"] for x in s["extra"]}
    silent = {x["alert"] for x in s["silentViolations"]}
    return {"hit": sum(e["alerted"] for e in s["expected"]), "expected": len(s["expected"]), "extra": len(s["extra"]),
            "silent": len(s["silentViolations"]), "hitItems": sorted(e["item"] for e in s["expected"] if e["alerted"]),
            "tag": lambda a: "정답 밖" if a["text"] in extra else ("알리면 안 되는 것" if a["text"] in silent else "정답 알림")}


def run_set(name, files):
    tot = {k: {"alerts": 0, "hit": 0, "expected": 0, "extra": 0, "silent": 0} for k in ("before", "after")}
    rows = []
    for f in files:
        d = json.load(open(f, encoding="utf-8"))
        m = d["meeting"]
        board = json.load(open(INP / f"boards/{m}.json", encoding="utf-8"))
        utt = utterances(m)
        before, _, _ = replay(d["alerts"], board, utt, rules=False)
        after, by_a, by_b = replay(d["alerts"], board, utt, rules=True)
        b, a = summ(m, before), summ(m, after)
        for k, v, al in (("before", b, before), ("after", a, after)):
            tot[k]["alerts"] += len(al)
            for x in ("hit", "expected", "extra", "silent"):
                tot[k][x] += v[x]
        lost = sorted(set(b["hitItems"]) - set(a["hitItems"]))
        gone = [{"rule": r, "itemId": g.get("itemId"), "evidenceSeqs": g["evidenceSeqs"], "text": g["text"], "label": b["tag"](g)}
                for r, gs in (("A", by_a), ("B", by_b)) for g in gs if g in before]
        rows.append({"file": pathlib.Path(f).name, "meeting": m, "before": {k: v for k, v in b.items() if k != "tag"},
                     "after": {k: v for k, v in a.items() if k != "tag"}, "lost": lost, "gone": gone})
        for g in gone:
            print(f"  {pathlib.Path(f).name:10s} 규칙 {g['rule']} {g['itemId']:9s} {g['label']:9s} {g['text'][:50]}")
    print(f"{name}: 알림 {tot['before']['alerts']} → {tot['after']['alerts']}, 정답 알림 {tot['before']['hit']} → {tot['after']['hit']}/{tot['before']['expected']}, "
          f"정답 밖 {tot['before']['extra']} → {tot['after']['extra']}, 알리면 안 되는 것 {tot['before']['silent']} → {tot['after']['silent']}, "
          f"잃은 정답 {[(r['file'], r['lost']) for r in rows if r['lost']]}")
    return {"total": tot, "meetings": rows}


def e2e():
    """E2E 3~6차 (개발 DB 회의 5~12) 알림을 그 회의의 마지막 보드·발언에 대 본다. 라벨은 없다."""
    url = os.environ.get("RAG_DATABASE_URL", "")
    if not url or url.rstrip("/").endswith("test"):
        return None
    import psycopg
    from wherewe.api import store
    out = []
    with psycopg.connect(url) as conn:
        for run, path in E2E_RUNS:
            p = ROOT / f"wherewe/eval/results/{path}/alerts.json"
            if not p.exists():
                continue
            by_meeting = json.load(open(p, encoding="utf-8"))
            by_meeting = by_meeting.get("alerts", by_meeting)          # 3차 파일만 {"source", "alerts": {회의: [...]}} 모양
            for mid, alerts in by_meeting.items():
                b = store.get_board(conn, int(mid), "agenda_board")
                utt = [{"seq": s, "text": t} for s, t in conn.execute(
                    "select seq, text from wherewe_utterances where meeting_id = %s order by seq", (int(mid),))]
                alerts = [{**a, "evidenceSeqs": a.get("evidenceSeqs") or a.get("evidence_seqs") or []} for a in alerts]
                board = b["payload"] if b else {}
                kept, by_a, by_b = replay(alerts, board, utt)
                echo = Toolbox(board, utt)
                for a in alerts:
                    rule = "A" if a in by_a else "B" if a in by_b else \
                        "#44" if a["kind"] == "missing_owner_or_due" and echo.echo_todo(a.get("itemId")) else "-"
                    out.append({"run": run, "meeting": int(mid), "itemId": a.get("itemId"), "text": a.get("text"), "blocked": rule})
                    print(f"  E2E {run} 회의 {mid} {a.get('itemId') or '':9s} {'막힘(규칙 ' + rule + ')' if rule != '-' else '-':10s} {(a.get('text') or '')[:50]}")
    return out


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "design"
    if which == "design":
        res = {"note": "모델 호출 0번. 규칙을 정할 때 본 자료. 기준 wherewe/docs/SCAN_ALERT_NOISE.md",
               "C~E a1": run_set("C~E (a1/, 한 번)", sorted(glob.glob(str(INP / "a1/[CDE]*.json"))))}
        for s in (0, 1, 2):
            res[f"C~E s{s}"] = run_set(f"C~E s{s} (a1_recheck)", sorted(glob.glob(str(INP / f"a1_recheck/*.s{s}.json"))))
        ee = e2e()
        if ee is not None:
            res["e2e"] = ee
    else:
        res = {"note": "모델 호출 0번. 규칙을 커밋한 뒤 처음 연 자료. 기준 wherewe/docs/SCAN_ALERT_NOISE.md",
               "A~B": run_set("A~B (a1/, 한 번)", sorted(glob.glob(str(INP / "a1/[AB]*.json"))))}
    json.dump(res, open(str(OUT).format(which), "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
