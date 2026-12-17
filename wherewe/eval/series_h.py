"""시리즈 H: #80·#82 뒤 ①·② 를 처음 보는 회의에서 다시 재기 (docs/SERIES_H_EVAL.md). 시리즈 G 실행기(series_g.py)와 같은 순서.

  python -m wherewe.eval.series_h ingest     # H 확정 회의록을 팀 RAG(시험 DB)에 넣는다 (임베딩만, 0원)
  python -m wherewe.eval.series_h collect    # 재생 보드·① 결과를 ② 입력 자리로 옮긴다 (0원)
  python -m wherewe.eval.series_h report     # 결과 모으기 → wherewe/eval/results/series_h/summary.json (0원)

순서 (SERIES_H_EVAL.md 4절):
  1) ingest  2) python wherewe/replay/replay_meeting.py H1..H4 --provider openai
  3) python -m wherewe.agents.run_agent1 H1..H4 --mode fixed --scan --past --provider openai --tag s0|s1
  4) collect  5) python -m wherewe.eval.review_server_2 h --samples 0 1 --modes S1-late  6) report
"""
import json
import pathlib
import shutil
import sys

from wherewe.eval import series_g

ROOT = pathlib.Path(__file__).resolve().parents[2]
SYN = ROOT / "wherewe/data/synthetic"
MEETINGS = ["H1", "H2", "H3", "H4"]
INPUTS = ROOT / "wherewe/eval/inputs/review_server"
OUT = ROOT / "wherewe/eval/results/series_h"


def ingest():
    series_g.MEETINGS = MEETINGS
    series_g.ingest()


def collect():
    (INPUTS / "a1_h").mkdir(parents=True, exist_ok=True)
    for m in MEETINGS:
        shutil.copy(ROOT / f"out/replay/{m}/final_board.json", INPUTS / f"boards/{m}.json")
        st = ROOT / f"out/replay/{m}/status.json"
        if st.exists():
            shutil.copy(st, INPUTS / f"boards/{m}.status.json")
        for s in range(3):
            src = ROOT / f"out/agent1/{m}/fixed_past_scan_s{s}.json"
            if src.exists():
                shutil.copy(src, INPUTS / f"a1_h/{m}.s{s}.json")
    print("옮김:", sorted(p.name for p in (INPUTS / "a1_h").glob("*.json")))


def _hits(alerts, seqs):
    return [a for a in alerts if set(a["evidenceSeqs"]) & seqs]


def report():
    from wherewe.agents.run_agent1 import seq
    out = {"a1": [], "a1Cost": 0.0, "replay": {}, "review": None}
    for m in MEETINGS:
        st = INPUTS / f"boards/{m}.status.json"
        if st.exists():
            out["replay"][m] = json.loads(st.read_text())
    for s in range(2):                                                             # 표본 둘 (SERIES_H_EVAL.md 4-1절)
        row = {"sample": s, "expected": 0, "found": 0, "silent": 0, "extra": 0, "alerts": 0, "modelErrors": 0,
               "deferredTopicAlerts": 0, "attitudeAlerts": 0,                      # H1: 미룬 주제·다짐에 낸 알림
               "ownerDeferred": 0, "ownerDeferredFound": 0,                        # H2: 담당만 미룬 할 일
               "replyOwnerMissing": 0, "startOnlyFound": 0, "startOnly": 0,        # H4: 답한 사람에 담당 없음, '~부터' 할 일
               "silentByItem": {}, "byItem": {}}
        for m in MEETINGS:
            p = INPUTS / f"a1_h/{m}.s{s}.json"
            if not p.exists():
                continue
            r = json.loads(p.read_text())
            lab = json.loads((SYN / f"{m}.labels.json").read_text(encoding="utf-8"))
            sc, al = r["score"], r["alerts"]
            row["expected"] += len(sc["expected"])
            row["found"] += sum(e["alerted"] for e in sc["expected"])
            row["silent"] += len(sc["silentViolations"])
            row["extra"] += len(sc["extra"])
            row["alerts"] += len(al)
            row["modelErrors"] += len(r.get("modelErrors") or [])
            out["a1Cost"] += r["usage"]["costUSD"]
            found = {e["item"]: e["alerted"] for e in sc["expected"]}
            row["byItem"].update(found)
            for v in sc["silentViolations"]:
                for k in v["nonItems"]:
                    row["silentByItem"][k] = row["silentByItem"].get(k, 0) + 1
            for n in lab["non_items"]:
                ev = {seq(u) for u in n["utterances"]}
                if n.get("deferred_topic"):
                    row["deferredTopicAlerts"] += len(_hits(al, ev))
                if n.get("attitude"):
                    row["attitudeAlerts"] += len(_hits(al, ev))
            for mp in lab["plants"]["missing_owner_or_due"]:
                if mp.get("owner_deferred"):
                    row["ownerDeferred"] += 1
                    row["ownerDeferredFound"] += bool(found.get(mp["item"]))
                if mp.get("start_only"):
                    row["startOnly"] += 1
                    row["startOnlyFound"] += bool(found.get(mp["item"]))
            for ro in lab.get("reply_owner", []):
                ev = {seq(u) for u in ro["utterances"]}
                row["replyOwnerMissing"] += sum(1 for a in _hits(al, ev) if a["kind"] == "missing_owner_or_due" and "owner" in (a.get("missing") or []))
        out["a1"].append(row)
    rv = ROOT / "wherewe/eval/results/review_server_2/h_s01_S1-late.json"
    if rv.exists():
        out["review"] = json.loads(rv.read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for row in out["a1"]:
        print(f"① 표본 {row['sample']}: 정답 알림 {row['found']}/{row['expected']}, 알리면 안 되는 것 {row['silent']} {row['silentByItem']}, "
              f"정답 밖 {row['extra']}, 알림 {row['alerts']}, 모델 오류 {row['modelErrors']} | 미룬 주제 {row['deferredTopicAlerts']}·다짐 {row['attitudeAlerts']} | "
              f"담당만 미룸 {row['ownerDeferredFound']}/{row['ownerDeferred']} | 답한 사람에 담당 없음 {row['replyOwnerMissing']} | '부터' {row['startOnlyFound']}/{row['startOnly']}")
    print(f"① 비용 \\${out['a1Cost']:.4f} → {OUT.relative_to(ROOT)}/summary.json")


if __name__ == "__main__":
    {"ingest": ingest, "collect": collect, "report": report}[sys.argv[1]]()
