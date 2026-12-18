"""규칙 C(창 첫 줄이 담당 미룸 말이면 앞 줄 알림과 같은 할 일로 보고 막기)를 받아 둔 ① 알림에 대 본다. 모델 호출 없음 (0원).
기준: wherewe/docs/ALERT_OWNER_DEFER_DUP.md

  python -m wherewe.eval.owner_defer_dup_check     → wherewe/eval/results/owner_defer_dup_check.json

- 알림을 원래 난 순서대로 다시 넣으며 emit_alert 와 같은 순서로 검사한다:
  결정 되풀이(#44) → 규칙 A → 규칙 B·C(refers_back) → 같은 일 겹침(#35). 전·후는 규칙 C(tools.OWNER_DEFER_RULE)만 다르다.
- 고정 방식은 막혀도 다음 판단 입력이 바뀌지 않아 다시 넣은 결과가 실제와 같다. 보드는 마지막 보드로 본다(한계, scan_noise_check 와 같음).
- 개발 자료: H(a1_h). 확인 자료: A~E(a1), C~E(a1_recheck), F(a1_f), G(a1_g), 개발 DB 의 E2E·실제 회의 알림(RAG_DATABASE_URL 이 개발 DB 일 때).
"""
import glob
import json
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.agents import tools as T
from wherewe.agents.run_agent1 import load_utterances, score
from wherewe.agents.tools import Toolbox

INP = ROOT / "wherewe/eval/inputs/review_server"
OUT = ROOT / "wherewe/eval/results/owner_defer_dup_check.json"
SETS = (("개발 H (a1_h)", "a1_h"), ("확인 A~E (a1, 한 번)", "a1"), ("확인 C~E (a1_recheck)", "a1_recheck"),
        ("확인 F (a1_f)", "a1_f"), ("확인 G (a1_g)", "a1_g"))


def replay(alerts, board, utt, rule_c):
    """원래 순서대로 다시 넣은 뒤 (남은 알림, 규칙 C 로만 막힌 알림과 그 앞 알림)."""
    T.OWNER_DEFER_RULE = rule_c
    tb = Toolbox(board, utt)
    kept, by_c = [], []
    for a in alerts:
        a = {**a, "evidenceSeqs": a.get("evidenceSeqs") or a.get("evidence_seqs") or []}
        mo = a["kind"] == "missing_owner_or_due"
        if mo and tb.echo_todo(a.get("itemId")):
            continue
        if mo and tb.scan_on_decision(a.get("itemId"), a["evidenceSeqs"]):
            continue
        if mo:
            prev = tb.refers_back(a["kind"], a["evidenceSeqs"])
            if prev is not None:
                T.OWNER_DEFER_RULE = False
                only_c = tb.refers_back(a["kind"], a["evidenceSeqs"]) is None
                T.OWNER_DEFER_RULE = rule_c
                if only_c:
                    by_c.append({"blocked": a, "previous": tb.alerts[prev]})
                continue
        if tb._same_as_earlier(a["kind"], a["evidenceSeqs"], a.get("pastRef")):
            continue
        kept.append(a)
        tb.alerts.append(a)
    T.OWNER_DEFER_RULE = True
    return kept, by_c


def line(utt, seqs):
    by = {u["seq"]: u["text"] for u in utt}
    return " / ".join(f"[{s}] {by.get(s, '')}" for s in seqs)


def synthetic(folder):
    rows = []
    for f in sorted(glob.glob(str(INP / folder / "*.json"))):
        d = json.load(open(f, encoding="utf-8"))
        m = d.get("meeting") or re.match(r"[A-Z]\d", pathlib.Path(f).name).group(0)
        board = json.load(open(INP / f"boards/{m}.json", encoding="utf-8"))
        utt = load_utterances(m)
        before, _ = replay(d["alerts"], board, utt, False)
        after, by_c = replay(d["alerts"], board, utt, True)
        sb, sa = score(m, before), score(m, after)
        hit = lambda s: {e["item"] for e in s["expected"] if e["alerted"]}
        rows.append({"file": pathlib.Path(f).name, "meeting": m, "alerts": [len(before), len(after)],
                     "hit": [len(hit(sb)), len(hit(sa))], "expected": len(sa["expected"]), "lost": sorted(hit(sb) - hit(sa)),
                     "extra": [len(sb["extra"]), len(sa["extra"])], "silent": [len(sb["silentViolations"]), len(sa["silentViolations"])],
                     "blockedByC": [{"blocked": f"{x['blocked'].get('itemId')} {x['blocked']['evidenceSeqs']} {x['blocked']['missing']} {x['blocked']['text'][:60]}",
                                     "blockedLines": line(utt, x["blocked"]["evidenceSeqs"]),
                                     "previous": f"{x['previous'].get('itemId')} {x['previous']['evidenceSeqs']} {x['previous']['text'][:60]}",
                                     "previousLines": line(utt, x["previous"]["evidenceSeqs"])} for x in by_c]})
    return rows


def dev_db():
    url = os.environ.get("RAG_DATABASE_URL", "")
    if not url or url.rstrip("/").endswith("test"):
        return None
    import psycopg
    from wherewe.api import store
    out = []
    with psycopg.connect(url) as conn:
        mids = [r[0] for r in conn.execute("SELECT DISTINCT meeting_id FROM wherewe_alerts ORDER BY 1")]
        for mid in mids:
            alerts = [{"kind": k, "text": t, "evidenceSeqs": list(ev or []), "itemId": iid, "pastRef": pr, "missing": mi}
                      for k, t, ev, iid, pr, mi in conn.execute(
                          "SELECT kind, text, evidence_seqs, item_id, past_ref, missing FROM wherewe_alerts WHERE meeting_id = %s ORDER BY id", (mid,))]
            utt = [{"seq": s, "text": t} for s, t in conn.execute(
                "SELECT seq, text FROM wherewe_utterances WHERE meeting_id = %s ORDER BY seq", (mid,))]
            b = store.get_board(conn, mid, "agenda_board")
            board = b["payload"] if b else {}
            before, _ = replay(alerts, board, utt, False)
            after, by_c = replay(alerts, board, utt, True)
            out.append({"meeting": mid, "alerts": [len(before), len(after)],
                        "blockedByC": [{"blocked": f"{x['blocked'].get('itemId')} {x['blocked']['evidenceSeqs']} {x['blocked']['text'][:60]}",
                                        "blockedLines": line(utt, x["blocked"]["evidenceSeqs"]),
                                        "previous": f"{x['previous'].get('itemId')} {x['previous']['evidenceSeqs']} {x['previous']['text'][:60]}",
                                        "previousLines": line(utt, x["previous"]["evidenceSeqs"])} for x in by_c]})
    return out


def main():
    res = {"note": "모델 호출 0번. 기준 wherewe/docs/ALERT_OWNER_DEFER_DUP.md. 각 [전, 후] 는 규칙 C 를 끈 것과 켠 것"}
    for name, folder in SETS:
        rows = synthetic(folder)
        tot = {k: [sum(r[k][0] for r in rows), sum(r[k][1] for r in rows)] for k in ("alerts", "hit", "extra", "silent")}
        tot["expected"] = sum(r["expected"] for r in rows)
        tot["blockedByC"] = sum(len(r["blockedByC"]) for r in rows)
        tot["lostMeetings"] = [(r["file"], r["lost"]) for r in rows if r["lost"]]
        res[name] = {"total": tot, "records": rows}
        print(f"{name}: 기록 {len(rows)}, 알림 {tot['alerts'][0]} → {tot['alerts'][1]}, 정답 알림 {tot['hit'][0]} → {tot['hit'][1]}/{tot['expected']}, "
              f"정답 밖 {tot['extra'][0]} → {tot['extra'][1]}, 알리면 안 되는 것 {tot['silent'][0]} → {tot['silent'][1]}, "
              f"규칙 C 로 막힘 {tot['blockedByC']}, 정답 잃은 기록 {tot['lostMeetings']}")
        for r in rows:
            for x in r["blockedByC"]:
                print(f"   {r['file']}: 막힘 {x['blockedLines'][:70]}\n      앞 알림 {x['previousLines'][:90]}")
    db = dev_db()
    if db is not None:
        res["개발 DB (E2E·실제 회의)"] = db
        n = sum(len(r["blockedByC"]) for r in db)
        print(f"개발 DB: 회의 {len(db)}, 알림 {sum(r['alerts'][0] for r in db)} → {sum(r['alerts'][1] for r in db)}, 규칙 C 로 막힘 {n}")
        for r in db:
            for x in r["blockedByC"]:
                print(f"   회의 {r['meeting']}: 막힘 {x['blockedLines'][:70]}\n      앞 알림 {x['previousLines'][:90]}")
    else:
        print("개발 DB: RAG_DATABASE_URL 이 개발 DB 가 아니라 건너뜀")
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("→", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
