"""재생이 남긴 최종 보드(out/replay/<M>/final_board.json)를 정답 라벨과 맞춘다.
사용: python wherewe/replay/score_boards.py [A1 A2 ...]  (없으면 10개 전부)
기준: EVAL_CRITERIA 와 같은 말. 분자/분모로 적는다. 기준을 바꾸려고 이 파일을 고치지 않는다.
"""
import json, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
SYN = ROOT / "wherewe/data/synthetic"
ALL = ["A1", "A2", "A3", "A4", "A5", "A6", "B1", "B2", "B3", "B4"]
seq = lambda u: int(u.split("-u")[1])


def ev_seqs(d):
    return {seq(u) for v in d["evidence"].values() for u in v}


def score(m):
    lab = json.load(open(SYN / f"{m}.labels.json", encoding="utf-8"))
    bd = json.load(open(ROOT / f"out/replay/{m}/final_board.json", encoding="utf-8"))
    st = json.load(open(ROOT / f"out/replay/{m}/status.json", encoding="utf-8"))
    dps = [d for a in bd["agendas"] for d in a.get("decisionPoints", [])]
    todos = [t for a in bd["agendas"] for t in a.get("todos", [])]
    r = {"m": m, "calls": st["llmCalls"] + sum(st[k]["calls"] for k in
         ("agendaClassification", "agendaSummary", "agendaStatus", "agendaOpinions", "agendaTodos", "agendaOffTopic")),
         "errors": st["errors"], "decisions": [], "items": [], "extraTodos": 0, "nonItemTodos": 0,
         "falseDecided": 0, "weak": 0}
    used = set()
    for d in lab["decisions"]:
        ev, conf = ev_seqs(d), {seq(u) for u in d["evidence"].get("confirm", [])}
        got = [x for x in dps if x["status"] == "DECIDED" and set(x["evidenceSeqs"]) & ev]
        used |= {id(x) for x in got}
        r["decisions"].append({"id": d["id"], "found": bool(got), "withConfirm": any(set(x["evidenceSeqs"]) & conf for x in got),
                               "weak": [x["status"] for x in dps if x["status"] != "DECIDED" and set(x["evidenceSeqs"]) & ev]})
    r["falseDecided"] = sum(1 for x in dps if x["status"] == "DECIDED" and id(x) not in used)
    tused = set()
    for it in lab["action_items"]:
        ev = {seq(u) for u in it["evidence"]}
        got = [t for t in todos if set(t["evidenceSeqs"]) & ev]
        tused |= {id(t) for t in got}
        r["items"].append({"id": it["id"], "found": bool(got), "due": bool(got) and (bool(got[0]["dueText"]) == bool(it["due"])),
                           "ownerName": bool(got) and (got[0]["assigneeName"] == it["owner"]) if it["owner"] else bool(got)})
    non = {seq(u) for n in lab["non_items"] for u in n["utterances"]}
    for t in todos:
        if id(t) in tused: continue
        r["nonItemTodos" if set(t["evidenceSeqs"]) & non else "extraTodos"] += 1
    return r


def main():
    ms = sys.argv[1:] or ALL
    tot = {"dec": [0, 0], "decc": [0, 0], "item": [0, 0], "due": [0, 0], "own": [0, 0]}
    print(f"{'회의':<4}{'호출':>5}{'오류':>5}  {'결정(찾음/전체)':<14}{'할일(찾음/전체)':<14}{'기한일치':<8}{'담당일치':<8}{'정답밖 할일':<10}{'안해도될 할일':<10}{'정답밖 DECIDED':<12}")
    for m in ms:
        try: r = score(m)
        except FileNotFoundError: print(m, "결과 없음"); continue
        d, i = r["decisions"], r["items"]
        f = lambda xs, k: sum(1 for x in xs if x[k])
        due_ok, own_ok = f([x for x in i if x["found"]], "due"), f([x for x in i if x["found"]], "ownerName")
        print(f"{m:<4}{r['calls']:>5}{r['errors']:>5}  {f(d,'found')}/{len(d):<12}{f(i,'found')}/{len(i):<12}{due_ok}/{f(i,'found'):<6}{own_ok}/{f(i,'found'):<6}{r['extraTodos']:<10}{r['nonItemTodos']:<10}{r['falseDecided']}")
        for k, xs, ok in (("dec", d, "found"), ("decc", d, "withConfirm"), ("item", i, "found")):
            tot[k][0] += f(xs, ok); tot[k][1] += len(xs)
        tot["due"][0] += due_ok; tot["due"][1] += f(i, "found"); tot["own"][0] += own_ok; tot["own"][1] += f(i, "found")
        miss = [x["id"] for x in d if not x["found"]] + [x["id"] for x in i if not x["found"]]
        if miss: print("     놓친 것:", ", ".join(miss), "| 약한 합의로 나온 결정:", [(x["id"], x["weak"]) for x in d if x["weak"]])
    print(f"합계  결정 {tot['dec'][0]}/{tot['dec'][1]} (확정 발언까지 {tot['decc'][0]}/{tot['decc'][1]}), 할 일 {tot['item'][0]}/{tot['item'][1]}, "
          f"찾은 할 일 중 기한 일치 {tot['due'][0]}/{tot['due'][1]}, 담당 일치 {tot['own'][0]}/{tot['own'][1]}")


if __name__ == "__main__":
    main()
