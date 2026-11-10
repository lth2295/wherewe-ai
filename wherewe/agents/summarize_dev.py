"""run_dev.sh 가 남긴 결과를 합쳐서 방식별 평균을 낸다. 사용: python -m wherewe.agents.summarize_dev"""
import glob, json, pathlib, statistics as st
ROOT = pathlib.Path(__file__).resolve().parents[2]
rows = {}
for f in sorted(glob.glob(str(ROOT / "out/agent1/*/*_past_scan_r*.json"))):
    d = json.load(open(f, encoding="utf-8"))
    r = d["score"]
    rows.setdefault((d["mode"], d["meeting"]), []).append({
        "hit": sum(e["alerted"] for e in r["expected"]), "exp": len(r["expected"]), "early": sum(1 for e in r["expected"] if e["alerted"] and not e["timely"]),
        "wrong": len(r["silentViolations"]) + len(r["extra"]), "calls": d["llmCalls"], "err": d.get("modelErrors", 0)})
print(f"{'방식':<7}{'회의':<5}{'반복':>3}  {'정답 찾음(평균)':<16}{'틀린 알림(평균)':<16}{'호출(평균)':<10}{'이른 알림':<6}")
tot = {}
for (mode, m), rs in sorted(rows.items()):
    h, e, w, c = (st.mean(x["hit"] for x in rs), rs[0]["exp"], st.mean(x["wrong"] for x in rs), st.mean(x["calls"] for x in rs))
    print(f"{mode:<8}{m:<5}{len(rs):>3}  {h:.1f}/{e:<12}{w:<16.1f}{c:<10.0f}{sum(x['early'] for x in rs)}")
    t = tot.setdefault(mode, [0, 0, 0, 0]); t[0] += h; t[1] += e; t[2] += w; t[3] += c
for mode, (h, e, w, c) in tot.items():
    print(f"합계 {mode}: 정답 {h:.1f}/{e}, 틀린 알림 {w:.1f}, 호출 {c:.0f}")
