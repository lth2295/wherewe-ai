"""R6(다른 칸 근거 표시도 숫자 검사 근거로) 0원 확인. 기준: docs/ASK_CHANGED_DECISION.md 7절.
저장된 모델 답 원문을 고치기 전(R6 끔)·뒤 검사로 다시 검사해 달라진 칸을 모두 적는다. 새 호출 0.

  python -m wherewe.eval.ask_cross_cite_check            # 파일만
  python -m wherewe.eval.ask_cross_cite_check --db       # + 개발 DB 의 check_answer 기록 (RAG_DATABASE_URL)
"""
import argparse
import json
import pathlib

from wherewe.agents import answer3 as A

EVAL = pathlib.Path(__file__).parent
INP = EVAL / "inputs" / "ask_changed"
OUT = EVAL / "results" / "ask_cross_cite.json"


def before(raw, lines, hits):
    """고치기 전 검사: R6 만 끈다 (R2·R4·R5 는 그대로)."""
    orig = A._check
    A._check = lambda box, valid, blob_of, prefix, ic=True, *rest: orig(box, valid, blob_of, prefix, ic)
    try:
        return A.check_answer(raw, lines, hits)
    finally:
        A._check = orig


def cross_boxes(raw):
    """다른 칸 표시가 있는 칸 이름 (회의 칸의 [지N], 지난 회의록 칸의 [회N])."""
    o = A._parse(raw or "") or {}
    out = []
    for box, other in (("meeting", "지"), ("past", "회")):
        t = ((o.get(box) or {}).get("text") or "")
        if any(p == other for p, _ in A._INLINE.findall(t)):
            out.append(box)
    return out


def diff(raw, lines, hits):
    b, a = before(raw, lines, hits), A.check_answer(raw, lines, hits)
    return [{"box": k, "before": bool(b[k]), "after": bool(a[k]), "text": (a[k] or b[k] or {}).get("text") or
             ((A._parse(raw) or {}).get(k) or {}).get("text"), "notesBefore": b["notes"]}
            for k in ("meeting", "past") if bool(b[k]) != bool(a[k])]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", action="store_true")
    args = ap.parse_args()
    rep = {}

    # C1: E2E 6차 실행 69 (입력은 개발 DB 에서 다시 만든 것, 검색 점수가 실행 기록과 같음)
    q = json.loads((EVAL / "inputs" / "ask_cross_cite" / "e2e6_run69.json").read_text(encoding="utf-8"))
    raw = next(a for a in json.loads((EVAL / "results" / "e2e_real_6" / "answers.json").read_text(encoding="utf-8"))
               if a["run"] == 69)["check_answer"]["raw"]
    b, a = before(raw, q["lines"], q["hits"]), A.check_answer(raw, q["lines"], q["hits"])
    rep["C1_run69"] = {"before": {"meeting": b["meeting"], "past": bool(b["past"]), "notes": b["notes"]},
                       "after": {"meeting": a["meeting"], "past": bool(a["past"]), "notes": a["notes"]}}

    # C2: ask_changed.json 의 모든 답 (e2e·eval, v1·v2, 표본)
    res = json.loads((EVAL / "results" / "ask_changed.json").read_text(encoding="utf-8"))
    cases = {q["id"]: q for st in ("e2e", "eval") for q in json.loads((INP / f"{st}.json").read_text(encoding="utf-8"))}
    n = cross = 0
    changed = []
    for key, rows in sorted(res.items()):
        for qid, r in rows.items():
            n += 1
            cross += len(cross_boxes(r["raw"]))
            for d in diff(r["raw"], cases[qid]["lines"], cases[qid]["hits"]):
                changed.append({"key": key, "id": qid, **d})
    rep["C2_ask_changed"] = {"answers": n, "crossBoxes": cross, "changed": changed}

    # C2: answer_rag.json (예전 세 칸 답변 평가 캐시). 입력이 따로 있어 다른 칸 표시 수만 센다:
    # R6 은 다른 칸 표시가 있는 칸에서만 근거 글을 늘리므로 0 이면 결과도 같다
    cache = json.loads((EVAL / "cache" / "answer_rag.json").read_text(encoding="utf-8"))
    rep["C2_answer_rag"] = {"answers": len(cache), "crossBoxes": sum(len(cross_boxes(v["text"])) for v in cache.values())}

    if args.db:
        import psycopg
        from wherewe.db.db import database_url
        with psycopg.connect(database_url()) as conn:
            rows = conn.execute("select run_id, result from wherewe_tool_calls where tool = 'check_answer' order by run_id").fetchall()
        hit = [{"run": run, "boxes": cross_boxes(r.get("raw")), "kept": r.get("kept"), "dropped": r.get("dropped")}
               for run, r in rows if r and cross_boxes(r.get("raw"))]
        rep["C2_dev_db"] = {"checkAnswerRows": len(rows), "withCross": hit}

    OUT.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: (v if k != "C2_ask_changed" else {**v, "changed": len(v["changed"])}) for k, v in rep.items()},
                     ensure_ascii=False, indent=1))
    for c in rep["C2_ask_changed"]["changed"]:
        print("달라짐:", c)


if __name__ == "__main__":
    main()
