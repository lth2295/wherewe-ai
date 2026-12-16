"""알림 도구의 담당·기한 검사 고침(말 부분만, '부터' 빼기)을 받아 둔 ① 판단 원문으로 잰다. 모델 호출 없음 (0원). 기준: docs/ALERT_GUARD_SPEAKER.md

  python -m wherewe.eval.alert_guard_check      → wherewe/eval/results/alert_guard_check.json

- 고정 방식은 이미 낸 알림을 다음 판단 입력에 넣지 않으므로, 막혔던 원문 알림을 새 도구에 다시 대 보면 다시 돌린 것과 같다 (#59 와 같은 방식).
- 담당 이름 검사·기한 검사로 막힌 판단만 고른다. 새 도구(emit_alert 전체)에 그 판단의 줄 번호 자리로 다시 넣는다.
  결정 되풀이 검사는 마지막 보드로, 겹침 검사는 그 기록에서 이미 낸 알림으로 근사한다.
- 자료: C~E (a1_recheck, 표본 셋), F (a1_f, 표본 셋), G (a1_g, 표본 셋 — 참고, 결과를 본 뒤 찾은 원인), 개발 DB 의 E2E·실제 회의 판단.
"""
import glob
import json
import os
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
INPUTS = ROOT / "wherewe/eval/inputs/review_server"
SYN = ROOT / "wherewe/data/synthetic"
OUT = ROOT / "wherewe/eval/results/alert_guard_check.json"
BLOCKS = ("근거 줄에 담당이 이미 나왔어요", "근거 줄에 기한 표현이 있어요")


def raw_alerts(e):
    try:
        r = json.loads(e.get("raw") or "")
    except ValueError:
        return []
    if "alerts" in r:
        return r["alerts"] or []
    return [r] if r.get("decision") == "알림" else []


def replay_record(meeting, rec, fixed):
    """막힌 원문 알림을 도구에 다시 넣은 뒤 알림 목록. fixed=False 면 지금 main 의 도구(이번 두 규칙을 끔)."""
    from wherewe.agents import tools as T
    from wherewe.agents.run_agent1 import load_utterances
    from wherewe.agents.tools import Toolbox
    T.GUARD_SPEECH_ONLY = fixed
    utt = load_utterances(meeting)
    names = [x["name"] for x in json.loads((SYN / "agendas" / f"{meeting}.agendas.json").read_text(encoding="utf-8"))["attendees"]]
    board = json.loads((INPUTS / f"boards/{meeting}.json").read_text(encoding="utf-8"))
    tb = Toolbox(board, utt, names=names)
    tb.alerts = [dict(a) for a in rec["alerts"]]
    released = []
    for e in rec["log"]:
        if not any(b in (e.get("reason") or "") for b in BLOCKS):
            continue
        for a in raw_alerts(e):
            if a.get("kind") != "missing_owner_or_due":
                continue
            tb.now_seq = e["atSeq"]
            n0 = len(tb.alerts)
            r = tb.emit_alert(a.get("kind"), a.get("text", ""), a.get("evidence_seqs") or [], a.get("reason") or "",
                              item_id=a.get("item_id") or e.get("key"), missing=a.get("missing"))
            if r.get("ok"):
                released.append({"key": e.get("key"), "oldBlock": e["reason"][:40], "evidenceSeqs": tb.alerts[n0]["evidenceSeqs"], "text": a.get("text", "")[:70]})
    T.GUARD_SPEECH_ONLY = True
    return tb.alerts, released


def compare(meeting, rec):
    from wherewe.agents.run_agent1 import score
    old_alerts, old_rel = replay_record(meeting, rec, fixed=False)
    new_alerts, new_rel = replay_record(meeting, rec, fixed=True)
    old_keys = {(x["key"], tuple(x["evidenceSeqs"])) for x in old_rel}
    before, after = score(meeting, old_alerts), score(meeting, new_alerts)
    got = lambda sc: sum(x["alerted"] for x in sc["expected"])
    newly = [x["item"] for x, y in zip(before["expected"], after["expected"]) if y["alerted"] and not x["alerted"]]
    silent_new = [v for v in after["silentViolations"] if v not in before["silentViolations"]]
    return {"meeting": meeting, "released": [x for x in new_rel if (x["key"], tuple(x["evidenceSeqs"])) not in old_keys],
            "expected": len(after["expected"]), "foundBefore": got(before), "foundAfter": got(after), "newlyFound": newly,
            "silentBefore": len(before["silentViolations"]), "silentAfter": len(after["silentViolations"]), "silentNew": silent_new,
            "extraBefore": len(before["extra"]), "extraAfter": len(after["extra"])}


def synthetic():
    rows = []
    for d, pat in (("a1_recheck", r"([A-Z]\d)\.s(\d)"), ("a1_f", r"([A-Z]\d)\.s(\d)"), ("a1_g", r"([A-Z]\d)\.s(\d)")):
        for p in sorted(glob.glob(str(INPUTS / d / "*.json"))):
            m = re.search(pat, pathlib.Path(p).name)
            rec = json.loads(pathlib.Path(p).read_text())
            row = compare(m.group(1), rec)
            row.update(source=d, sample=int(m.group(2)))
            rows.append(row)
    return rows


def dev_db():
    """개발 DB 의 E2E·실제 회의: 서버 판단 기록에서 막힌 원문 알림을 새 검사(담당·기한 부분만)에 대 본다."""
    import psycopg
    from wherewe.agents import tools as T
    from wherewe.agents.tools import SELF_WORDS, due_word, speaker_and_text

    def still(miss, said_full, said_speech, fixed):
        T.GUARD_SPEECH_ONLY = fixed
        said = said_speech if fixed else said_full
        r = ("due" in miss and due_word(said)) or ("owner" in miss and SELF_WORDS.search(said))
        T.GUARD_SPEECH_ONLY = True
        return bool(r)
    out = []
    with psycopg.connect(os.environ["RAG_DATABASE_URL"]) as c:
        for mid, key, reason, raw in c.execute("SELECT meeting_id, item_key, reason, raw FROM wherewe_assistant_decisions "
                                               "WHERE reason LIKE '근거 줄에 담당이 이미%%' OR reason LIKE '근거 줄에 기한 표현이%%' ORDER BY id"):
            text = {s: t for s, t in c.execute("SELECT seq, text FROM wherewe_utterances WHERE meeting_id = %s", (mid,))}
            for a in raw_alerts({"raw": raw}):
                miss, ev = a.get("missing") or [], a.get("evidence_seqs") or []
                full = " ".join(text.get(s, "") for s in ev)
                speech = " ".join(speaker_and_text({"text": text.get(s, "")})[1] for s in ev)
                old_ok, new_ok = not still(miss, full, speech, False), not still(miss, full, speech, True)
                out.append({"meeting": mid, "key": key, "oldBlock": reason[:40], "released": new_ok and not old_ok, "text": (a.get("text") or "")[:70]})
    return out


def main():
    rows = synthetic()
    db = dev_db()
    summary = {}
    for src in ("a1_recheck", "a1_f", "a1_g"):
        rs = [r for r in rows if r["source"] == src]
        summary[src] = {"records": len(rs), "released": sum(len(r["released"]) for r in rs),
                        "foundBefore": sum(r["foundBefore"] for r in rs), "foundAfter": sum(r["foundAfter"] for r in rs),
                        "expected": sum(r["expected"] for r in rs),
                        "silentBefore": sum(r["silentBefore"] for r in rs), "silentAfter": sum(r["silentAfter"] for r in rs),
                        "newlyFound": [f"{r['meeting']}.s{r['sample']}:{i}" for r in rs for i in r["newlyFound"]],
                        "silentNew": [f"{r['meeting']}.s{r['sample']}:{v['nonItems']}" for r in rs for v in r["silentNew"]],
                        "extraBefore": sum(r["extraBefore"] for r in rs), "extraAfter": sum(r["extraAfter"] for r in rs)}
    summary["dev_db"] = {"blocked": len(db), "released": sum(x["released"] for x in db)}
    OUT.write_text(json.dumps({"summary": summary, "rows": rows, "devDb": db}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for r in rows:
        for x in r["released"]:
            print(r["source"], r["meeting"], f"s{r['sample']}", x["key"], x["evidenceSeqs"], x["oldBlock"][:20], "|", x["text"][:50])
    for x in db:
        if x["released"]:
            print("dev_db", x["meeting"], x["key"], x["oldBlock"][:20], "|", x["text"][:50])
    print("→", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
