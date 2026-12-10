"""세 칸 답변 v2·v3 비교 (기준: wherewe/docs/ASK_QUALITY_3.md, 먼저 커밋).

  # 개발용: 처음 세 칸 답변 평가의 질문 50개 (입력은 12-09 에 만든 inputs/ask_changed/eval.json 그대로)
  python -m wherewe.eval.ask3_eval --run --set dev --versions v2,v3 --samples 0,1
  # 최종용 입력 만들기 (모델 안 부름. 질문 시점 발언·보드와 지난 회의록 검색 결과를 파일로 고정)
  # C~E 회의록은 시험 DB 에만 있다 (개발 DB 로 만들면 검색 결과가 모두 빈다, 12-10)
  set -a && . ./.env && set +a && export RAG_DATABASE_URL="$RAG_TEST_DATABASE_URL" HF_HUB_OFFLINE=1
  python -m wherewe.eval.ask3_eval --build-final
  # 최종: 확정 질문 43개, 한 번만
  python -m wherewe.eval.ask3_eval --run --set final --versions v2,v3 --samples 0,1,2
  python -m wherewe.eval.ask3_eval --report --set dev

- 모델 답·판정 원문은 cache/ask3_answer.json · cache/ask3_judge.json 에 남긴다. 12-09 에 받은 같은 입력의 답(cache/ask_changed*.json)은 읽기만 해서 다시 쓴다.
- 판정기는 v1 그대로 (run_eval.JUDGE, answer-judge-v1).
"""
import argparse, hashlib, json, pathlib, re, sys
from collections import Counter, defaultdict

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "wherewe/data/tools"))
SYN = ROOT / "wherewe/data/synthetic"
DEV_IN = ROOT / "wherewe/eval/inputs/ask_changed/eval.json"
FINAL_IN = ROOT / "wherewe/eval/inputs/ask3/final.json"
CACHE = ROOT / "wherewe/eval/cache/ask3_answer.json"
JCACHE = ROOT / "wherewe/eval/cache/ask3_judge.json"
OLD = [ROOT / "wherewe/eval/cache/ask_changed.json", ROOT / "wherewe/eval/cache/ask_changed_judge.json"]
RES = ROOT / "wherewe/eval/results/ask3.json"
PRICE_IN, PRICE_OUT = 0.10, 0.50
# 개발용에서 v3 규칙이 겨냥한 문항 (문서 4절)
TARGET = {"R1": ["Q25"], "R2": ["Q30", "Q45"], "R3": ["Q22"], "R4": ["Q49"]}
VAGUE = re.compile(r"명시되지 않|적혀 있지 않|나오지 않았|언급되지 않")


class Cached:
    """같은 (표본, 시스템, 사용자 글) 이면 캐시 원문을 쓴다. 새 캐시에 없으면 12-09 캐시를 읽고, 거기도 없을 때만 모델을 부른다."""

    def __init__(self, llm, path, sample, old=None):
        self.llm, self.path, self.sample = llm, path, sample
        self.cache = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self.old = json.loads(old.read_text(encoding="utf-8")) if old and old.exists() else {}
        self.new = [0, 0, 0]
        self.reused = 0

    def generate(self, system, user, timeout_s):
        k = hashlib.sha256(f"{self.sample}\n{system}\n{user}".encode()).hexdigest()[:24]
        if k not in self.cache and k in self.old:
            self.cache[k] = self.old[k]
            self.reused += 1
            self.path.write_text(json.dumps(self.cache, ensure_ascii=False, indent=1), encoding="utf-8")
        if k not in self.cache:
            if self.llm is None:
                raise SystemExit("캐시에 없는 호출 (--cache-only)")
            r = self.llm.generate(system, user, timeout_s)
            self.cache[k] = {"text": r.text, "in": r.input_tokens or 0, "out": r.output_tokens or 0}
            self.new[0] += 1; self.new[1] += self.cache[k]["in"]; self.new[2] += self.cache[k]["out"]
            self.path.write_text(json.dumps(self.cache, ensure_ascii=False, indent=1), encoding="utf-8")
        return type("R", (), {"text": self.cache[k]["text"]})()


def build_final():
    from wherewe.agents.agent1 import _board_brief
    from wherewe.agents.past_minutes import make_search_fn
    from wherewe.agents.run_agent1 import load_boards
    d = json.load(open(SYN / "questions_ask3.json", encoding="utf-8"))
    if d.get("status") != "confirmed":
        raise SystemExit("질문이 확정되지 않았다")
    rows, fns = [], {}
    for q in d["questions"]:
        m = q["asked_in"]
        if m not in fns:
            sc = [json.loads(l) for l in open(SYN / f"{m}.script.jsonl", encoding="utf-8") if '"speaker"' in l]
            fns[m] = ([{"seq": i + 1, "text": r["text"]} for i, r in enumerate(sc)], load_boards(m), make_search_fn(m))
        allines, boards, fn = fns[m]
        now = int(q["asked_after"].split("-u")[1])
        bs = [b for b in boards if (b.get("basedOnSeq") or 0) <= now]
        rows.append({"id": q["id"], "asked_in": m, "type": q["type"], "shape": q["shape"], "question": q["question"],
                     "gold": q["gold_answer"], "gold_evidence": q["gold_evidence"], "boxes": q["boxes"], "not_found": q["not_found"],
                     "brief": _board_brief(bs[-1]) if bs else "", "lines": [u for u in allines if u["seq"] <= now], "hits": fn(q["question"], 5)})
    FINAL_IN.parent.mkdir(parents=True, exist_ok=True)
    FINAL_IN.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"최종 입력 {len(rows)}개 → {FINAL_IN}")


def box_ok(q, r):
    if "boxes" in q:                                      # 최종: required / allowed / forbidden
        if q["not_found"]:
            return r["status"] == "not_found"
        have = {"meeting": bool(r["meeting"]), "past": bool(r["past"])}
        return all(have[b] for b, v in q["boxes"].items() if v == "required") and not any(
            have[b] for b, v in q["boxes"].items() if v == "forbidden")
    e = q["expect"]                                       # 개발용: v1 기준 (참고)
    return (bool(r["meeting"]) == e["meeting_box"] and bool(r["past"]) == e["past_minutes_box"]
            and (r["status"] == "not_found") == e["not_found"])


def run(st, versions, samples, cache_only):
    from wherewe.agents import answer3 as A
    from wherewe.eval.run_eval import JUDGE
    llm = None
    if not cache_only:
        from wherewe.team_api import make_llm
        llm, _ = make_llm(RAG_LLM_PROVIDER="openai")
    cases = json.loads((DEV_IN if st == "dev" else FINAL_IN).read_text(encoding="utf-8"))
    res = json.loads(RES.read_text(encoding="utf-8")) if RES.exists() else {}
    spent, reused = [0, 0, 0], 0
    for v in versions:
        for s in samples:
            key = f"{st}|{v}|s{s}"
            if st == "final" and key in res:
                raise SystemExit(f"{key} 는 이미 돌렸다 (최종은 한 번만)")
            c, jc = Cached(llm, CACHE, s, OLD[0]), Cached(llm, JCACHE, s, OLD[1])
            out = {}
            for q in cases:
                raw = c.generate(A.prompt_text(v), A.build_user(q["question"], q["brief"], q["lines"], q["hits"]), 40.0).text
                r = A.check_answer(raw, q["lines"], q["hits"])
                row = {"status": r["status"], "meeting": r["meeting"], "past": r["past"], "notes": r["notes"], "raw": raw,
                       "boxOk": box_ok(q, r)}
                if q["type"] != "none" and r["status"] == "answered":
                    txt = " ".join(x["text"] for x in (r["meeting"], r["past"]) if x)
                    j = jc.generate(JUDGE, f"질문: {q['question']}\n정답 요약: {q['gold']}\n모델의 답: {txt}", 40.0).text
                    try:
                        row["same"] = bool(json.loads(j[j.index("{"):j.rindex("}") + 1]).get("same"))
                    except ValueError:
                        row["same"] = None
                out[q["id"]] = row
            res[key] = out
            RES.parent.mkdir(parents=True, exist_ok=True)
            RES.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
            for i in range(3):
                spent[i] += c.new[i] + jc.new[i]
            reused += c.reused + jc.reused
            print(f"{key} 끝 (새 호출 {c.new[0] + jc.new[0]}, 12-09 캐시 다시 씀 {c.reused + jc.reused})", flush=True)
    cost = spent[1] / 1e6 * PRICE_IN + spent[2] / 1e6 * PRICE_OUT
    print(f"새 호출 {spent[0]}번, 입력 {spent[1]} · 출력 {spent[2]} 토큰, ${cost:.4f} (캐시 다시 씀 {reused}번)")


def evidence_hit(q, r, gold_maps):
    gold = set(q.get("gold_evidence") or [])
    if not gold or not (r["meeting"] or r["past"]):
        return None
    m = q["asked_in"]
    got = {f"{m}-u{c:03d}" for c in (r["meeting"] or {}).get("cites", [])}
    line_items, item_ev = gold_maps
    for c in (r["past"] or {}).get("cites", []):
        if 1 <= c <= len(q["hits"]):
            h = q["hits"][c - 1]
            if (h["doc"], h["text"]) in line_items:
                mm, ids = line_items[(h["doc"], h["text"])]
                for i in ids:
                    got |= item_ev[mm].get(i, set())
    return bool(got & gold)


def gold_maps():
    import baseline_vector as bv
    from rag.loaders.minutes import section_lines
    line_items, item_ev = {}, {}
    for m in [f"{s}{i}" for s in "CDE" for i in range(1, 5)]:
        mins, mp, ev = bv.load_meeting(m)
        item_ev[m] = ev
        for sec in mins["sections"]:
            for i, text in enumerate(section_lines(sec["content"])):
                line_items[(mins["meetingId"], text)] = (m, mp["lines"].get(sec["title"], [])[i:i + 1])
    return line_items, item_ev


def report(st):
    res = json.loads(RES.read_text(encoding="utf-8"))
    cases = {q["id"]: q for q in json.loads((DEV_IN if st == "dev" else FINAL_IN).read_text(encoding="utf-8"))}
    gm = gold_maps() if st == "final" else None
    agg = defaultdict(list)
    for key in sorted(k for k in res if k.startswith(st + "|")):
        _, v, s = key.split("|")
        rows = res[key]
        ex = [k for k in rows if cases[k]["type"] != "none"]
        box = sum(r["boxOk"] for r in rows.values())
        same = sum(1 for k in ex if rows[k].get("same"))
        none_ok = sum(1 for k, r in rows.items() if cases[k]["type"] == "none" and r["status"] == "not_found")
        dropped = sum(len(r["notes"]) for r in rows.values())
        vague = [k for k in ex if VAGUE.search(" ".join(x["text"] for x in (rows[k]["meeting"], rows[k]["past"]) if x))]
        line = f"{key}: 칸 구분 {box}/{len(rows)}, 답 정확도 {same}/{len(ex)}, 없음 {none_ok}/{len(rows) - len(ex)}, 버린 칸 {dropped}, '명시 안 됨' 류 {len(vague)}"
        if st == "final":
            eh = [evidence_hit(cases[k], rows[k], gm) for k in rows]
            eh = [x for x in eh if x is not None]
            line += f", 근거 일치 {sum(eh)}/{len(eh)}"
            by = defaultdict(lambda: [0, 0])
            for k in ex:
                by[cases[k]["shape"]][0] += bool(rows[k].get("same")); by[cases[k]["shape"]][1] += 1
            line += " | 모양별 답 " + ", ".join(f"{sh} {a}/{b}" for sh, (a, b) in sorted(by.items()))
        print(line)
        agg[v].append((box, same, none_ok))
        if st == "dev":
            for rule, ids in TARGET.items():
                print(f"   {rule}: " + ", ".join(f"{i} 칸{'O' if rows[i]['boxOk'] else 'X'}/답{'O' if rows[i].get('same') else ('-' if cases[i]['type'] == 'none' else 'X')}/{rows[i]['status']}" for i in ids))
    for v, xs in agg.items():
        n = len(xs)
        print(f"{st} {v} 평균 ({n}표본): 칸 구분 {sum(x[0] for x in xs) / n:.1f}, 답 정확도 {sum(x[1] for x in xs) / n:.1f}, 없음 {sum(x[2] for x in xs) / n:.1f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build-final", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--set", default="dev", choices=["dev", "final"])
    ap.add_argument("--versions", default="v2,v3")
    ap.add_argument("--samples", default="0,1")
    ap.add_argument("--cache-only", action="store_true")
    a = ap.parse_args()
    if a.build_final:
        build_final()
    if a.run:
        run(a.set, a.versions.split(","), [int(x) for x in a.samples.split(",")], a.cache_only)
    if a.report:
        report(a.set)


if __name__ == "__main__":
    main()
