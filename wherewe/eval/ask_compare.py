"""질문 답변: 고정 방식 vs 에이전트 방식 비교 (docs/EVAL_CRITERIA.md 의 '더 물어보기' 지표와 판정 프롬프트 answer-judge-v1 그대로).
재생 결과(out/replay/<M>/boards.jsonl)가 있어야 한다. run_eval.py 와 같은 질문·같은 채점을 쓰고, 방식만 바꾼다.
사용:
  python -m wherewe.eval.ask_compare --split dev   --mode agent --provider openai      # 다듬기용 (개발용 질문만)
  python -m wherewe.eval.ask_compare --split final --mode agent --provider openai \
         --baseline out/eval/final/answers.json                                         # 최종: 한 번만. 끝나면 잠긴다 (--force 로만 다시)
  --provider echo 는 모델 없이 모양만 확인한다 (결과 폴더 이름이 따로 붙는다)
최종 질문에서는 고정 방식을 다시 돌리지 않는다. 이미 끝난 최종 시험의 answers.json 을 --baseline 으로 받아 나란히 보여 준다.
"""
import argparse, json, os, pathlib, sys, time
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "wherewe/data/tools"))

from wherewe.eval.run_eval import JUDGE, JUDGE_VERSION, SPLITS, SYN, evidence_of_hits, seq_of   # noqa: E402

PRICE_IN, PRICE_OUT = 0.10, 0.50          # gpt-6-luna, 100만 토큰당 달러


class Counter:
    def __init__(self, llm):
        self.llm, self.calls, self.inp, self.out = llm, 0, 0, 0

    def generate(self, system, user, timeout_s):
        self.calls += 1
        r = self.llm.generate(system, user, timeout_s)
        self.inp += getattr(r, "input_tokens", None) or 0
        self.out += getattr(r, "output_tokens", None) or 0
        return r

    def dollars(self):
        return (self.inp * PRICE_IN + self.out * PRICE_OUT) / 1e6


def summarize(rows, label, ids=None):
    """질문 결과 목록 → 지표 글. ids 가 있으면 그 질문만."""
    rows = [r for r in rows if ids is None or r["id"] in ids]
    n = len(rows)
    out = [f"### {label} ({n}개)"]
    sep = sum(1 for r in rows if (bool(r['meeting']) == r['expect']['meeting_box'] and bool(r['past']) == r['expect']['past_minutes_box']
                                   and (r['status'] == 'not_found') == r['expect']['not_found']))
    ex = [r for r in rows if r["type"] != "none"]
    same = sum(1 for r in ex if r["status"] == "answered" and r.get("same"))
    ev = [r for r in rows if r["status"] == "answered" and r["type"] != "none" and r["evidenceHit"] is not None]
    none = [r for r in rows if r["type"] == "none"]
    out += [f"- 칸 구분 정확도 (목표 85%): {sep}/{n}",
            f"- 답 정확도 (목표 80%, 분모=답이 있어야 하는 질문): {same}/{len(ex)}",
            f"- 근거 일치율 (목표 85%): {sum(1 for r in ev if r['evidenceHit'])}/{len(ev)}",
            f"- 없음 정확도 (목표 85%): {sum(1 for r in none if r['status'] == 'not_found')}/{len(none)}",
            f"- 코드가 버린 칸: {sum(len(r['notes']) for r in rows)}개, 실패: {sum(1 for r in rows if r['status'] == 'failed')}개"]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", required=True, choices=["dev", "final"])
    ap.add_argument("--mode", required=True, choices=["fixed", "agent"])
    ap.add_argument("--provider", default="openai", choices=["echo", "openai"])
    ap.add_argument("--baseline", help="비교할 이전 결과(answers.json). 최종 질문의 고정 방식은 이걸 쓴다")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if a.split == "final" and a.mode == "fixed" and not a.baseline:
        print("알림: 최종 질문의 고정 방식은 이미 돌렸어요. 다시 돌리면 같은 시험을 두 번 보는 거라 --baseline 으로 이전 결과를 받는 걸 권해요.")
    ms = SPLITS[a.split]
    tag = f"ask-{a.split}-{a.mode}" + ("" if a.provider == "openai" else "-echo")
    out = ROOT / "out/eval" / tag
    out.mkdir(parents=True, exist_ok=True)
    if a.split == "final" and (out / "DONE").exists() and not a.force:
        raise SystemExit("이 최종 시험은 이미 끝났어요. 결과를 본 뒤 고쳐서 다시 돌리면 최종 시험이 아니에요 (--force)")
    from baseline_vector import build_gold
    from wherewe.agents.agent1 import _board_brief
    from wherewe.agents.answer3 import answer3
    from wherewe.agents.answer_agent import answer_agent
    from wherewe.agents.past_minutes import make_search_fn
    from wherewe.agents.run_agent1 import load_boards
    line_items, item_ev = build_gold()
    if a.provider == "openai":
        from rag.llm import make_llm
        raw_llm, tmo = make_llm({**os.environ, "RAG_LLM_PROVIDER": "openai"})
    else:
        raw_llm = type("E", (), {"generate": lambda s, sy, u, t: type("R", (), {"text": '{"same": false}' if "same" in sy else
                      '{"meeting":{"text":"","cites":[]},"past":{"text":"","cites":[]},"general":{"text":""}}'})()})()
    ans_llm, judge_llm = Counter(raw_llm), Counter(raw_llm)
    qs = [q for q in json.load(open(SYN / "questions.json", encoding="utf-8"))["questions"] if q["asked_in"] in ms]
    qf = out / "answers.json"
    done = json.load(open(qf, encoding="utf-8")) if qf.exists() else {}
    searchers, cache = {}, {}
    t0 = time.time()
    for q in qs:
        if q["id"] in done:
            continue
        m = q["asked_in"]
        if m not in cache:
            rows = [json.loads(l) for l in open(SYN / f"{m}.script.jsonl", encoding="utf-8") if '"speaker"' in l]
            cache[m] = ([{"seq": i + 1, "text": r["text"]} for i, r in enumerate(rows)], load_boards(m))
            searchers[m] = make_search_fn(m)
        allines, boards = cache[m]
        now = seq_of(q["asked_after"])
        lines = [u for u in allines if u["seq"] <= now]
        bs = [b for b in boards if (b.get("basedOnSeq") or 0) <= now]
        brief = _board_brief(bs[-1]) if bs else ""
        c0, i0, o0 = ans_llm.calls, ans_llm.inp, ans_llm.out
        if a.mode == "fixed":
            hits = searchers[m](q["question"], 5)
            r = answer3(ans_llm, q["question"], brief, lines, hits)
            searches = [{"query": q["question"], "k": 5, "count": len(hits), "new": len(hits)}]
        else:
            r = answer_agent(ans_llm, q["question"], brief, lines, searchers[m])
            hits, searches = r["hits"], r["searches"]
        row = {"id": q["id"], "asked_in": m, "type": q["type"], "expect": q["expect"], "status": r["status"], "notes": r["notes"],
               "meeting": r["meeting"], "past": r["past"], "general": r["general"], "hitDocs": [(h["doc"], h["text"]) for h in hits],
               "searches": searches, "llmCalls": ans_llm.calls - c0, "inTokens": ans_llm.inp - i0, "outTokens": ans_llm.out - o0}
        gold = set(q["gold_evidence"])
        mev = {f"{m}-u{c:03d}" for c in (r["meeting"] or {}).get("cites", [])}
        pev = evidence_of_hits([hits[c - 1] for c in (r["past"] or {}).get("cites", []) if 1 <= c <= len(hits)], line_items, item_ev)
        row["evidenceHit"] = bool((mev | pev) & gold) if (r["meeting"] or r["past"]) else None
        past_gold = {u for u in gold if not u.startswith(m + "-")}
        row["recallAny"] = bool(evidence_of_hits(hits, line_items, item_ev) & past_gold) if past_gold else None
        if r["status"] == "answered" and q["type"] != "none":
            txt = " ".join(x["text"] for x in (r["meeting"], r["past"]) if x)
            try:
                j = judge_llm.generate(JUDGE, f"질문: {q['question']}\n정답 요약: {q['gold_answer']}\n모델의 답: {txt}", 40.0).text
                row["same"] = bool(json.loads(j[j.index("{"):j.rindex("}") + 1]).get("same"))
            except Exception:
                row["same"] = None
        done[q["id"]] = row
        json.dump(done, open(qf, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"질문 {q['id']} {r['status']} (모델 {row['llmCalls']}번, 찾기 {len(searches)}번)", flush=True)

    rows = list(done.values())
    L = [f"# 질문 답변 비교 — {a.mode} ({a.split}, {', '.join(ms)}, 모델 {os.environ.get('RAG_LLM_MODEL', '-')}, 판정 프롬프트 {JUDGE_VERSION})", ""]
    L += summarize(rows, f"{a.mode} 이번 실행")
    calls = sum(r["llmCalls"] for r in rows)
    inp, outp = sum(r["inTokens"] for r in rows), sum(r["outTokens"] for r in rows)
    srch = sorted(len(r["searches"]) for r in rows)
    L += ["", f"- 답변 모델 호출 {calls}번 (질문당 평균 {calls / max(len(rows), 1):.1f}), 토큰 입력 {inp} / 출력 {outp}, 약 ${(inp * PRICE_IN + outp * PRICE_OUT) / 1e6:.4f}",
          f"- 찾기 횟수 분포: 0번 {srch.count(0)}개, 1번 {srch.count(1)}개, 2번 {srch.count(2)}개, 3번 이상 {sum(1 for x in srch if x >= 3)}개 (고정 방식은 항상 1번)",
          "- 판정 호출은 위 비용에 넣지 않았어요 (두 방식 모두 같은 판정 프롬프트)"]
    if a.baseline:
        base = json.load(open(a.baseline, encoding="utf-8"))
        ids = set(base) & set(done)
        brow = [base[i] for i in sorted(ids)]
        L += ["", f"## 같은 질문 {len(ids)}개로 나란히 (baseline = {a.baseline})", ""]
        L += summarize(brow, "baseline (이전 실행, 고정 방식)")
        L += [""] + summarize([done[i] for i in sorted(ids)], f"{a.mode} 이번 실행")
        diff = [i for i in sorted(ids) if (base[i]["status"], bool(base[i]["meeting"]), bool(base[i]["past"]), base[i].get("same"))
                != (done[i]["status"], bool(done[i]["meeting"]), bool(done[i]["past"]), done[i].get("same"))]
        L += ["", f"- 결과가 달라진 질문 {len(diff)}개: {', '.join(diff) if diff else '없음'}",
              "- 두 실행은 시점이 다르고(같은 모델이라도 답이 조금씩 흔들릴 수 있음) 질문 수가 적어서, 1~2문항 차이는 우열로 읽지 않아요."]
    (out / "report.md").write_text("\n".join(L) + f"\n\n(소요 {int(time.time() - t0)}초)\n", encoding="utf-8")
    if a.split == "final":
        (out / "DONE").write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
    print("\n".join(L))
    print(f"\n저장: {out}/report.md")


if __name__ == "__main__":
    main()
