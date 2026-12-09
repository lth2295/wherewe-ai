"""① 알림 겹침 규칙(tools.Toolbox._same_as_earlier)을 이미 받아 둔 ① 알림 순서에 적용해 본다. 모델 호출 없음(0원).
사용: python wherewe/eval/alert_dedup_check.py [<a1_recheck 폴더>]
- 저장소의 ① 결과(eval/inputs/review_server/a1/A1~E4.json, 고치기 전 코드), E2E 3차(results/e2e_real_3/alerts.json),
  있으면 다른 브랜치의 고친 뒤 ① 결과(a1_recheck/<회의>.s<k>.json)를 알림이 난 순서대로 다시 넣으며 막히는 것을 센다.
- 새 발언 읽기 창은 1줄부터 6줄씩이라(run_agent1·live_assistant 같음) 창 첫 줄은 (첫 근거 줄 - 1) // 6 * 6 + 1 로 어림한다.
- 정답 라벨이 있는 회의(A~E)는 run_agent1.score 로 정답 알림 수, 정답 밖, 알리면 안 되는 것을 전후로 잰다.
"""
import glob, json, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.agents.tools import Toolbox
from wherewe.agents.run_agent1 import score


def replay(alerts):
    tb = Toolbox({}, [])
    kept, blocked = [], []
    for a in alerts:
        iid = str(a.get("itemId") or "")
        tb.scope = f"scan@{(min(a['evidenceSeqs']) - 1) // 6 * 6 + 1}" if iid.startswith("scan@") else iid
        why = tb._same_as_earlier(a["kind"], a["evidenceSeqs"], a.get("pastRef"))
        if why:
            blocked.append({**a, "blockedBy": why})
        else:
            kept.append(a); tb.alerts.append(a)
    return kept, blocked


def summ(m, alerts):
    s = score(m, alerts)
    return {"hit": sum(e["alerted"] for e in s["expected"]), "expected": len(s["expected"]), "extra": len(s["extra"]), "silent": len(s["silentViolations"])}


def run_set(name, files):
    tot = {"alerts": 0, "kept": 0, "before": {"hit": 0, "expected": 0, "extra": 0, "silent": 0}, "after": {"hit": 0, "expected": 0, "extra": 0, "silent": 0}, "lostMeetings": [], "blocked": []}
    for f in files:
        d = json.load(open(f, encoding="utf-8"))
        m = d.get("meeting") or pathlib.Path(f).stem.split(".")[0]
        kept, blocked = replay(d["alerts"])
        b, a = summ(m, d["alerts"]), summ(m, kept)
        tot["alerts"] += len(d["alerts"]); tot["kept"] += len(kept)
        for k in b: tot["before"][k] += b[k]; tot["after"][k] += a[k]
        if a["hit"] < b["hit"]: tot["lostMeetings"].append(m)
        tot["blocked"] += [f"{m} {x['kind']} {x['evidenceSeqs']} {x['itemId']}: {x['text'][:40]} ← {x['blockedBy'][:30]}" for x in blocked]
    return name, tot


if __name__ == "__main__":
    sets = [run_set("고치기 전 ① (A1~E4, 저장소)", sorted(glob.glob(str(ROOT / "wherewe/eval/inputs/review_server/a1/*.json"))))]
    if len(sys.argv) > 1:
        for s in (0, 1, 2):
            sets.append(run_set(f"고친 뒤 ① 표본{s} (C1~E4)", sorted(glob.glob(f"{sys.argv[1]}/*.s{s}.json"))))
    out = {"sets": {}}
    for name, t in sets:
        out["sets"][name] = t
        print(f"{name}: 알림 {t['alerts']} → {t['kept']}, 정답 알림 {t['before']['hit']} → {t['after']['hit']} / {t['before']['expected']}, "
              f"정답 밖 {t['before']['extra']} → {t['after']['extra']}, 알리면 안 되는 것 {t['before']['silent']} → {t['after']['silent']}, 정답 잃은 회의 {t['lostMeetings']}")
    e2e = json.load(open(ROOT / "wherewe/eval/results/e2e_real_3/alerts.json", encoding="utf-8"))["alerts"]
    out["e2e_real_3"] = {}
    for mid, al in e2e.items():
        kept, blocked = replay(al)
        out["e2e_real_3"][mid] = {"alerts": len(al), "kept": [f"{x['kind']} {x['evidenceSeqs']} {x['itemId']}: {x['text']}" for x in kept],
                                  "blocked": [f"{x['kind']} {x['evidenceSeqs']} {x['itemId']}: {x['text']} ← {x['blockedBy']}" for x in blocked]}
        print(f"E2E 3차 회의 {mid}: 알림 {len(al)} → {len(kept)}")
        for x in blocked: print("   막힘", x["kind"], x["evidenceSeqs"], x["itemId"], x["text"][:45], "←", x["blockedBy"][:25])
    dst = ROOT / "wherewe/eval/results/alert_dedup_check.json"
    json.dump(out, open(dst, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
