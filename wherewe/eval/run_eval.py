"""WhereWe 전체 평가를 한 번에 돌린다 (docs/EVAL_CRITERIA.md 기준). 재생 결과(out/replay/<M>/)가 있어야 한다.
사용:
  python -m wherewe.eval.run_eval --split dev   --provider openai --modes fixed   # 스크립트 점검용 (개발용 회의)
  python -m wherewe.eval.run_eval --split final --provider openai                  # 최종 시험. 끝나면 잠긴다 (--force 로만 다시)
중간에 끊겨도 만들어진 결과 파일은 다시 만들지 않는다 (이어서 돈다).
"""
import argparse, json, os, pathlib, random, subprocess, sys, time
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "wherewe/data/tools"))

SYN = ROOT / "wherewe/data/synthetic"
SPLITS = {"dev": ["A1", "A2", "A3", "B1"], "final": ["A4", "A5", "A6", "B2", "B3", "B4"]}
JUDGE_VERSION = "answer-judge-v1"      # 이 프롬프트는 고정이다. 결과를 본 뒤 고치지 않는다.
JUDGE = """질문과 정답 요약, 모델의 답이 있다. 모델의 답이 정답 요약과 핵심 내용이 같은지만 판정해.
- 같은 값(숫자·날짜·선택·담당)을 말하면 true. 말투나 추가 설명이 달라도 된다.
- 핵심 값이 다르거나 빠졌거나 반대로 말하면 false.
JSON 하나만: {"same": true | false}"""


def sh(cmd):
    r = subprocess.run([sys.executable, "-m"] + cmd, cwd=ROOT, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"실패: {' '.join(cmd)}\n{r.stdout[-400:]}\n{r.stderr[-600:]}")


def seq_of(uid):
    return int(uid.split("-u")[1])


def evidence_of_hits(hits, line_items, item_ev):
    """지난 회의록 조각들이 근거로 가진 발언 번호들"""
    out = set()
    for h in hits:
        key = (h["doc"], h["text"])
        if key in line_items:
            m, ids = line_items[key]
            for i in ids:
                out |= item_ev[m].get(i, set())
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", required=True, choices=["dev", "final"])
    ap.add_argument("--provider", default="openai", choices=["echo", "openai"])
    ap.add_argument("--modes", default="agent,fixed", help="① 방식 (쉼표)")
    ap.add_argument("--force", action="store_true", help="최종 시험을 다시 돌린다 (결과를 본 뒤 고치고 다시 돌리는 것은 평가가 아니다)")
    a = ap.parse_args()
    modes = [m for m in a.modes.split(",") if m]
    ms = SPLITS[a.split]
    tag = a.split if a.provider == "openai" else a.split + "-echo"     # 가짜 모델 실행은 이름을 따로 써서 진짜 결과와 섞이지 않게 한다
    out = ROOT / "out/eval" / tag
    out.mkdir(parents=True, exist_ok=True)
    if a.split == "final" and (out / "DONE").exists() and not a.force:
        raise SystemExit("최종 시험은 이미 끝났어요. 다시 돌리려면 --force (결과를 본 뒤 고쳐서 다시 돌리면 최종 시험이 아니게 돼요)")
    t0 = time.time()
    # 1) ① , ② — 회의·방식마다 서로 영향이 없어서 3개씩 동시에 돈다 (호출 수와 비용은 같고 시간만 줄어든다)
    from concurrent.futures import ThreadPoolExecutor

    def job(m, mode):
        f1 = ROOT / f"out/agent1/{m}/{mode}_past_scan_{tag}.json"
        if not f1.exists():
            print(f"① {m} {mode} 시작", flush=True)
            sh(["wherewe.agents.run_agent1", m, "--mode", mode, "--provider", a.provider, "--past", "--scan", "--tag", tag, "--max-calls", "300"])
        f2 = ROOT / f"out/agent2/{m}/review_{tag}_{mode}.json"
        if not f2.exists():
            sh(["wherewe.agents.run_agent2", m, "--provider", a.provider, "--past", "--a1", str(f1), "--tag", f"{tag}_{mode}"])
        print(f"① ② {m} {mode} 끝", flush=True)

    with ThreadPoolExecutor(max_workers=3) as ex:
        for fut in [ex.submit(job, m, mode) for m in ms for mode in modes]:
            fut.result()                                   # 실패하면 여기서 멈춘다
    # 2) 질문
    from baseline_vector import build_gold
    from wherewe.agents.agent1 import _board_brief
    from wherewe.agents.answer3 import answer3
    from wherewe.agents.past_minutes import make_search_fn
    from wherewe.agents.run_agent1 import load_boards
    line_items, item_ev = build_gold()
    if a.provider == "openai":
        from rag.llm import make_llm
        llm, tmo = make_llm({**os.environ, "RAG_LLM_PROVIDER": "openai"})
    else:
        llm = type("E", (), {"generate": lambda s, sy, u, t: type("R", (), {"text": '{"same": false}' if "same" in sy else
                  '{"meeting":{"text":"","cites":[]},"past":{"text":"","cites":[]},"general":{"text":""}}'})()})()
    qs = [q for q in json.load(open(SYN / "questions.json", encoding="utf-8"))["questions"] if q["asked_in"] in ms]
    qf = out / "answers.json"
    done = json.load(open(qf, encoding="utf-8")) if qf.exists() else {}
    searchers, cache = {}, {}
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
        hits = searchers[m](q["question"], 5)
        r = answer3(llm, q["question"], _board_brief(bs[-1]) if bs else "", lines, hits)
        row = {"id": q["id"], "asked_in": m, "type": q["type"], "expect": q["expect"], "status": r["status"], "notes": r["notes"],
               "meeting": r["meeting"], "past": r["past"], "general": r["general"], "hitDocs": [(h["doc"], h["text"]) for h in hits]}
        gold = set(q["gold_evidence"])
        mev = {f"{m}-u{c:03d}" for c in (r["meeting"] or {}).get("cites", [])}
        pev = evidence_of_hits([hits[c - 1] for c in (r["past"] or {}).get("cites", []) if 1 <= c <= len(hits)], line_items, item_ev)
        row["evidenceHit"] = bool((mev | pev) & gold) if (r["meeting"] or r["past"]) else None
        past_gold = {u for u in gold if not u.startswith(m + "-")}
        row["recall5"] = bool(evidence_of_hits(hits, line_items, item_ev) & past_gold) if past_gold else None
        if r["status"] == "answered" and q["type"] != "none":
            txt = " ".join(x["text"] for x in (r["meeting"], r["past"]) if x)
            try:
                j = llm.generate(JUDGE, f"질문: {q['question']}\n정답 요약: {q['gold_answer']}\n모델의 답: {txt}", 40.0).text
                row["same"] = bool(json.loads(j[j.index("{"):j.rindex("}") + 1]).get("same"))
            except Exception:
                row["same"] = None
        done[q["id"]] = row
        json.dump(done, open(qf, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print(f"질문 {q['id']} {r['status']}", flush=True)

    # 3) 집계
    L = []
    P = lambda s="": (L.append(s), print(s))
    P(f"# 평가 결과 ({a.split}, {', '.join(ms)}, 모델 {os.environ.get('RAG_LLM_MODEL', '-')}, 판정 프롬프트 {JUDGE_VERSION})")
    P("\n## ① 회의 중 도우미 (정답 알림 찾음 / 틀린 알림 / 모델 호출 / 이른 알림)")
    for mode in modes:
        h = e = w = c = early = 0
        for m in ms:
            d = json.load(open(ROOT / f"out/agent1/{m}/{mode}_past_scan_{tag}.json", encoding="utf-8"))
            sc = d["score"]
            h += sum(x["alerted"] for x in sc["expected"]); e += len(sc["expected"])
            w += len(sc["silentViolations"]) + len(sc["extra"]); c += d["llmCalls"]
            early += sum(1 for x in sc["expected"] if x["alerted"] and not x["timely"])
        P(f"- {mode}: 정답 {h}/{e} ({100*h//max(e,1)}%), 틀린 알림 {w}, 호출 {c}, 이른 알림 {early}")
    P("\n## ② 마무리 확인 목록 (재현율 목표 80% / 정밀도 목표 70%, 라벨 기준)")
    for mode in modes:
        f = n = size = 0
        for m in ms:
            d = json.load(open(ROOT / f"out/agent2/{m}/review_{tag}_{mode}.json", encoding="utf-8"))["score"]
            f += sum(x["found"] for x in d["expected"]); n += len(d["expected"]); size += d["listSize"]
        P(f"- ①이 {mode}일 때: 재현율 {f}/{n} ({100*f//max(n,1)}%), 정밀도 {f}/{size} ({100*f//max(size,1)}%) — 라벨에 없는 진짜 항목은 오답 처리돼 낮게 나옴")
    rows = list(done.values())
    P(f"\n## 질문 ({len(rows)}개)")
    sep = sum(1 for r in rows if (bool(r['meeting']) == r['expect']['meeting_box'] and bool(r['past']) == r['expect']['past_minutes_box']
                                   and (r['status'] == 'not_found') == r['expect']['not_found']))
    P(f"- 칸 구분 정확도 (목표 85%): {sep}/{len(rows)} ({100*sep//max(len(rows),1)}%)")
    ans = [r for r in rows if r["type"] != "none" and r["status"] == "answered"]
    ex = [r for r in rows if r["type"] != "none"]
    same = sum(1 for r in ans if r.get("same"))
    P(f"- 답 정확도 (목표 80%, 분모=답이 있어야 하는 질문 {len(ex)}개, LLM 판정): {same}/{len(ex)} ({100*same//max(len(ex),1)}%) — 칸이 비어 답을 못 한 것도 틀린 것으로 센다")
    ev = [r for r in ans if r["evidenceHit"] is not None]
    P(f"- 근거 일치율 (목표 85%): {sum(1 for r in ev if r['evidenceHit'])}/{len(ev)}")
    none = [r for r in rows if r["type"] == "none"]
    P(f"- 없음 정확도 (목표 85%): {sum(1 for r in none if r['status']=='not_found')}/{len(none)}")
    rc = [r for r in rows if r["recall5"] is not None]
    P(f"- 검색 recall@5 (보고만): {sum(1 for r in rc if r['recall5'])}/{len(rc)}")
    dropped = sum(len(r["notes"]) for r in rows)
    P(f"- 코드가 버린 칸 {dropped}개 (이 중 실제로는 맞았던 것은 사람이 확인)")
    P("\n- 시리즈 B 질문은 위 집계에 섞여 있어요. 따로 보려면 answers.json 의 asked_in 이 B 로 시작하는 것만 보면 돼요.")
    # 사람 검수 표본 20%
    random.seed(20261110)
    pick = random.sample(rows, max(1, len(rows) // 5)) if rows else []
    rv = ["# 사람 검수 표본 (질문의 20%): 답이 정답 요약과 같은 뜻인지, 근거가 맞는지 확인해 주세요\n"]
    gold = {q["id"]: q for q in json.load(open(SYN / "questions.json", encoding="utf-8"))["questions"]}
    for r in pick:
        g = gold[r["id"]]
        rv.append(f"## {r['id']} ({r['asked_in']}) {g['question']}\n- 정답 요약: {g['gold_answer']}\n- 회의 칸: {(r['meeting'] or {}).get('text')}\n- 지난 회의록 칸: {(r['past'] or {}).get('text')}\n- 상태: {r['status']} / LLM 판정 same={r.get('same')}\n- 사람 판정: \n")
    (out / "review_sample.md").write_text("\n".join(rv), encoding="utf-8")
    (out / "report.md").write_text("\n".join(L) + f"\n\n(소요 {int(time.time()-t0)}초)\n", encoding="utf-8")
    if a.split == "final":
        (out / "DONE").write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
    print(f"\n저장: {out}/report.md, review_sample.md")


if __name__ == "__main__":
    main()
