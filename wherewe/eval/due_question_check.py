"""① 기한 검사에서 기한을 묻는 말의 '까지'를 뺀 효과를 받아 둔 모델 답으로 잰다. 모델 호출 없음(0원). 기준: wherewe/docs/DUE_QUESTION.md
사용: python wherewe/eval/due_question_check.py
- 판단 기록(log)에 모델 답 원문(raw)과 막힌 이유가 남은 결과만 쓴다: eval/inputs/review_server/a1_raw_2nd(C1~E4 1번),
  a1_recheck(표본 3번), E2E 3차(results/e2e_real_3/m*_ailog.txt 는 글이라 따로 적음).
- 고정 방식은 이미 낸 알림을 다음 판단 입력에 넣지 않으므로, 막혔던 원문 알림을 새 검사에 다시 대 보면 다시 돌린 것과 같다.
- '까지'로 막혔던 원문 알림 중 새 검사(담당 검사 포함)를 지나는 것을 그 판단의 줄 번호(atSeq) 자리에 끼우고,
  전후 모두 겹침 규칙(_same_as_earlier)을 지난 알림으로 run_agent1.score 를 잰다.
"""
import glob, json, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.agents.tools import Toolbox, DUE_WORDS, due_word, SELF_WORDS
from wherewe.agents.run_agent1 import score

SYN = ROOT / "wherewe/data/synthetic"
OLD_BLOCK = "기한 표현이 있어요('까지')"


def script(m):
    return [{"seq": i + 1, **json.loads(l)} for i, l in enumerate(open(SYN / f"{m}.script.jsonl", encoding="utf-8"))]


def dedup(alerts):
    tb = Toolbox({}, [])
    kept = []
    for a in alerts:
        if not tb._same_as_earlier(a["kind"], a["evidenceSeqs"], a.get("pastRef")):
            kept.append(a); tb.alerts.append(a)
    return kept


def raw_alerts(e):
    try:
        r = json.loads(e.get("raw") or "")
    except ValueError:
        return []
    if "alerts" in r:
        return r["alerts"] or []
    return [r] if r.get("decision") == "알림" else []


def released(d, utt):
    """'까지'로 막혔던 원문 알림 중 새 검사를 지나는 것."""
    text = {u["seq"]: u["text"] for u in utt}
    names = {u["speaker"] for u in utt}
    out, still = [], []
    for e in d["log"]:
        if OLD_BLOCK not in (e.get("reason") or ""):
            continue
        for a in raw_alerts(e):
            ev, miss = a.get("evidence_seqs") or [], a.get("missing") or []
            said = " ".join(text.get(s, "") for s in ev)
            if not ("due" in miss and DUE_WORDS.search(said) and DUE_WORDS.search(said).group(0) == "까지"):
                continue                                   # 이 원문 알림은 '까지' 때문에 막힌 것이 아님
            rec = {"kind": a.get("kind"), "text": a.get("text", ""), "evidenceSeqs": sorted(set(ev)), "itemId": a.get("item_id") or e["key"],
                   "pastRef": None, "missing": miss, "atSeq": e["atSeq"], "said": said}
            owner_blocked = "owner" in miss and (SELF_WORDS.search(said) or any(n in said for n in names))
            if due_word(said) or owner_blocked:
                still.append(rec)
            else:
                out.append(rec)
    return out, still


def summ(m, alerts):
    s = score(m, alerts)
    return {"hit": sum(e["alerted"] for e in s["expected"]), "expected": len(s["expected"]), "extra": len(s["extra"]), "silent": len(s["silentViolations"]),
            "hitItems": sorted(e["item"] for e in s["expected"] if e["alerted"])}


def run_set(name, files):
    tot = {k: 0 for k in ("alerts_before", "alerts_after", "hit_before", "hit_after", "expected", "extra_before", "extra_after", "silent_before", "silent_after")}
    rows = []
    for f in files:
        d = json.load(open(f, encoding="utf-8"))
        m = d["meeting"]
        rel, still = released(d, script(m))
        before = dedup(d["alerts"])
        merged = list(d["alerts"])                       # 원래 알림 순서는 그대로 두고, 풀린 알림은 줄 번호가 같거나 앞선 마지막 알림 뒤에 끼운다
        for r in rel:
            r = {k: v for k, v in r.items() if k != "said"}
            pos = max([i + 1 for i, x in enumerate(merged) if x["atSeq"] <= r["atSeq"]], default=0)
            merged.insert(pos, r)
        after = dedup(merged)
        b, a = summ(m, before), summ(m, after)
        for k, v in (("alerts_before", len(before)), ("alerts_after", len(after)), ("hit_before", b["hit"]), ("hit_after", a["hit"]),
                     ("expected", b["expected"]), ("extra_before", b["extra"]), ("extra_after", a["extra"]), ("silent_before", b["silent"]), ("silent_after", a["silent"])):
            tot[k] += v
        if rel or still:
            rows.append({"meeting": m, "file": pathlib.Path(f).name,
                         "released": [f"{r['itemId']} {r['evidenceSeqs']} {r['missing']}: {r['text']} | {r['said']}" for r in rel],
                         "stillBlocked": [f"{r['itemId']} {r['evidenceSeqs']}: {r['text']} | 기한 '{due_word(r['said'])}'" for r in still],
                         "keptAfterDedup": sum(1 for r in rel if any(x is not None and x.get("itemId") == r["itemId"] and x["evidenceSeqs"] == r["evidenceSeqs"] and x["atSeq"] == r["atSeq"] for x in after)),
                         "hitBefore": b["hitItems"], "hitAfter": a["hitItems"], "extra": [b["extra"], a["extra"]], "silent": [b["silent"], a["silent"]]})
    return name, tot, rows


if __name__ == "__main__":
    base = ROOT / "wherewe/eval/inputs/review_server"
    sets = [run_set("② 2차 ① 1번 (a1_raw_2nd)", sorted(glob.glob(str(base / "a1_raw_2nd/*.json"))))]
    for s in (0, 1, 2):
        sets.append(run_set(f"고친 뒤 ① 표본{s} (a1_recheck)", sorted(glob.glob(str(base / f"a1_recheck/*.s{s}.json")))))
    out = {}
    for name, t, rows in sets:
        out[name] = {"total": t, "meetings": rows}
        print(f"{name}: 알림 {t['alerts_before']} → {t['alerts_after']}, 정답 알림 {t['hit_before']} → {t['hit_after']} / {t['expected']}, "
              f"정답 밖 {t['extra_before']} → {t['extra_after']}, 알리면 안 되는 것 {t['silent_before']} → {t['silent_after']}")
        for r in rows:
            for x in r["released"]:
                print(f"   풀림 {r['meeting']} {x}")
            for x in r["stillBlocked"]:
                print(f"   그대로 막힘 {r['meeting']} {x}")
            if r["hitBefore"] != r["hitAfter"]:
                print(f"   {r['meeting']} 정답 {r['hitBefore']} → {r['hitAfter']}")
    dst = ROOT / "wherewe/eval/results/due_question_check.json"
    json.dump(out, open(dst, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("저장:", dst.relative_to(ROOT))
