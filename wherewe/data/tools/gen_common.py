import json, random, os

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "synthetic")
H, M, J, S = "태화", "민지", "준호", "서연"

RULES = [
    "결정 = 제품·업무 방향에 영향을 주는 합의. 회의 일정, 문서 공유 같은 진행 합의는 결정이 아님",
    "할 일 = 담당이 정해졌거나, 해야 한다고 합의됐지만 담당이 안 정해진 일. 말만 나온 가능성은 제외",
    "담당·기한 빠짐 = 할 일인데 담당 또는 기한이 발언에 없는 경우",
    "경계 사례(boundary)는 충돌 지표에서 제외하고, 별도 집계한다",
]


def build(meeting, script, spec_fn, seed):
    mid = meeting["id"]
    random.seed(seed)
    t = 5
    utts, tm = [], {}
    for i, (sp, tx, tags) in enumerate(script, 1):
        uid = f"{mid}-u{i:03d}"
        utts.append({"id": uid, "t": f"{t//60:02d}:{t%60:02d}", "speaker": sp, "text": tx})
        for tg in tags:
            tm.setdefault(tg, []).append(uid)
        t += int(3 + len(tx) * 0.22 + random.randint(0, 5))

    def ev(prefix):
        return {k.split(":")[1]: v for k, v in tm.items() if k.startswith(prefix + ":")}

    labels = {"status": "draft_unconfirmed", "confirmed_by": None, "confirmed_at": None,
              "meeting": meeting, "label_rules": RULES}
    labels.update(spec_fn(tm, ev))
    with open(os.path.join(OUT, f"{mid}.script.jsonl"), "w", encoding="utf-8") as f:
        for u in utts:
            f.write(json.dumps(u, ensure_ascii=False) + "\n")
    with open(os.path.join(OUT, f"{mid}.script.txt"), "w", encoding="utf-8") as f:
        for u in utts:
            f.write(f"{u['id'][3:]} {u['t']} {u['speaker']}: {u['text']}\n")
    with open(os.path.join(OUT, f"{mid}.labels.json"), "w", encoding="utf-8") as f:
        json.dump(labels, f, ensure_ascii=False, indent=2)
    print(mid, len(utts), "발언,", utts[-1]["t"])
