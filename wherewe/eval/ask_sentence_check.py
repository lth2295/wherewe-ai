"""R7(근거 검사를 문장 단위로) 0원 확인. 기준: docs/ASK_QUALITY_3.md 8절.
저장된 모델 답 원문을 고치기 전(R7 끔)·뒤 검사로 다시 검사해 달라진 칸을 모두 적는다. 새 호출 0.

  python -m wherewe.eval.ask_sentence_check
"""
import glob
import json
import pathlib

from wherewe.agents import answer3 as A
from wherewe.agents.tools import unsupported_tokens

EVAL = pathlib.Path(__file__).parent
ROOT = EVAL.parents[1]
OUT = EVAL / "results" / "ask_sentence_check.json"


def before(raw, lines, hits):
    """고치기 전 검사: R7 만 끈다 (글 전체를 한 문장으로 보면 걸린 칸은 통째로 버린다)."""
    orig = A.split_sentences
    A.split_sentences = lambda text: [text]
    try:
        return A.check_answer(raw, lines, hits)
    finally:
        A.split_sentences = orig


def diff(raw, lines, hits):
    """달라진 칸마다: 고치기 전 이유, 원문 글, 남은 글, 뺀 말. D3: 남은 글을 칸 근거로 다시 검사해 없는 말이 0개인지."""
    b, a = before(raw, lines, hits), A.check_answer(raw, lines, hits)
    obj = A._parse(raw or "") or {}
    seqmap = {u["seq"]: u["text"] for u in lines}
    out = []
    for k in ("meeting", "past"):
        if bool(b[k]) == bool(a[k]) and (b[k] or {}).get("text") == (a[k] or {}).get("text"):
            continue
        assert b[k] is None and a[k] is not None, ("통과하던 칸이 바뀌면 안 된다", k, b[k], a[k])
        why = [n for n in b["notes"] if n.startswith(f"{k} 칸을 버림")]
        assert why and "근거 글에 없는 말" in why[0], ("근거 글에 없는 말로 버린 칸만 달라져야 한다", why)
        # D3: 남은 글 전체를 칸 근거 + 글에 적은 다른 칸 표시 근거로 다시 검사
        cites = a[k]["cites"]
        if k == "meeting":
            blob = " ".join(seqmap[c] for c in cites)
            other = [int(n) for p, n in A._INLINE.findall(a[k]["text"]) if p == "지" and 1 <= int(n) <= len(hits)]
            blob += " " + " ".join(f"{hits[c - 1].get('title', '')} {hits[c - 1].get('text', '')}" for c in other)
        else:
            blob = " ".join(f"{hits[c - 1].get('title', '')} {hits[c - 1].get('text', '')}" for c in cites)
            other = [int(n) for p, n in A._INLINE.findall(a[k]["text"]) if p == "회" and int(n) in seqmap]
            blob += " " + " ".join(seqmap[c] for c in other)
        _, left = unsupported_tokens(A._INLINE.sub("", a[k]["text"]), blob)
        out.append({"box": k, "whyBefore": why[0], "original": (obj.get(k) or {}).get("text"), "kept": a[k]["text"],
                    "noteAfter": [n for n in a["notes"] if n.startswith(f"{k} 칸")], "unsupportedLeft": left})
    return out


def main():
    rep = {"changed": [], "answers": 0}
    # ask3.json: 개발(옛 질문 50개 = ask_changed/eval.json 입력)·최종(새 질문 43개)
    res = json.loads((EVAL / "results" / "ask3.json").read_text(encoding="utf-8"))
    inputs = {"dev": json.loads((EVAL / "inputs" / "ask_changed" / "eval.json").read_text(encoding="utf-8")),
              "final": json.loads((EVAL / "inputs" / "ask3" / "final.json").read_text(encoding="utf-8"))}
    cases = {st: {q["id"]: q for q in qs} for st, qs in inputs.items()}
    for key, rows in res.items():
        st = key.split("|")[0]
        for qid, r in rows.items():
            q = cases[st][qid]
            rep["answers"] += 1
            for d in diff(r["raw"], q["lines"], q["hits"]):
                rep["changed"].append({"file": "ask3", "key": key, "id": qid, "question": q["question"], "gold": q.get("gold"), **d})
    # ask_changed.json: 12-09 바뀐 결정 같이 말하기 (e2e·eval, v1·v2, 표본)
    res = json.loads((EVAL / "results" / "ask_changed.json").read_text(encoding="utf-8"))
    cases = {q["id"]: q for st in ("e2e", "eval") for q in json.loads((EVAL / "inputs" / "ask_changed" / f"{st}.json").read_text(encoding="utf-8"))}
    for key, rows in sorted(res.items()):
        for qid, r in rows.items():
            q = cases[qid]
            rep["answers"] += 1
            for d in diff(r["raw"], q["lines"], q["hits"]):
                rep["changed"].append({"file": "ask_changed", "key": key, "id": qid, "question": q["question"], "gold": q.get("gold"), **d})
    # 입력이 파일에 없어 다시 검사할 수 없는 답: "근거 글에 없는 말"로 버린 칸 수만 센다
    # (E2E 6차 실행 69 의 '3층' 은 R6 으로 이미 고쳤다: ASK_CHANGED_DECISION.md 7절)
    e2e = {}
    for f in sorted(glob.glob(str(EVAL / "results" / "e2e_real*" / "answers.json"))):
        notes = [n for a in json.loads(pathlib.Path(f).read_text(encoding="utf-8")) for n in ((a.get("check_answer") or {}).get("dropped") or [])]
        e2e[pathlib.Path(f).parent.name] = sum("근거 글에 없는 말" in n for n in notes)
    rag = {}
    for f in sorted(glob.glob(str(ROOT / "out" / "answer_rag" / "**" / "*.json"), recursive=True)):
        rows = json.loads(pathlib.Path(f).read_text(encoding="utf-8")).get("rows") or []
        rag[str(pathlib.Path(f).relative_to(ROOT))] = sum("근거 글에 없는 말" in n for r in rows for n in (r.get("notes") or []))
    rep["countOnly"] = {"e2e_real": e2e, "answer_rag (out/, 저장소 밖)": rag}

    OUT.write_text(json.dumps(rep, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"다시 검사한 답 {rep['answers']}개, 달라진 칸 {len(rep['changed'])}개, 남은 글의 없는 말 합계 "
          f"{sum(len(c['unsupportedLeft']) for c in rep['changed'])}")
    for c in rep["changed"]:
        print(f"- {c['file']} {c['key']} {c['id']} {c['box']}: {c['whyBefore']}\n    원문: {c['original']}\n    남음: {c['kept']}\n    정답: {c['gold']}")
    print("세기만:", json.dumps(rep["countOnly"], ensure_ascii=False))


if __name__ == "__main__":
    main()
