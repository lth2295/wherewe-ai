"""근거 검사가 두 자리 연도('22년')를 '2022년'으로도 읽게 한 고침의 0원 확인 (docs/LONG_MEETING_ASK.md 6절).
저장된 세 칸 답변 원문을 고치기 전(두 자리 연도 읽기 끔)·뒤 검사로 다시 검사해 달라진 칸을 적는다. 새 호출 0.

  python -m wherewe.eval.short_year_check    → wherewe/eval/results/short_year_check.json
"""
import json
import pathlib
import re

from wherewe.agents import answer3 as A
from wherewe.agents import tools as T

EVAL = pathlib.Path(__file__).parent
OUT = EVAL / "results" / "short_year_check.json"


def check(raw, lines, hits, fixed):
    orig = T._SHORT_YEAR
    if not fixed:
        T._SHORT_YEAR = re.compile(r"(?!x)x")
    try:
        return A.check_answer(raw, lines, hits)
    finally:
        T._SHORT_YEAR = orig


def main():
    cases = []
    res = json.loads((EVAL / "results" / "ask3.json").read_text(encoding="utf-8"))
    inputs = {"dev": json.loads((EVAL / "inputs" / "ask_changed" / "eval.json").read_text(encoding="utf-8")),
              "final": json.loads((EVAL / "inputs" / "ask3" / "final.json").read_text(encoding="utf-8"))}
    qmap = {st: {q["id"]: q for q in qs} for st, qs in inputs.items()}
    for key, rows in res.items():
        for qid, r in rows.items():
            cases.append(("ask3", key, qid, r["raw"], qmap[key.split("|")[0]][qid]))
    res = json.loads((EVAL / "results" / "ask_changed.json").read_text(encoding="utf-8"))
    qmap = {q["id"]: q for st in ("e2e", "eval") for q in json.loads((EVAL / "inputs" / "ask_changed" / f"{st}.json").read_text(encoding="utf-8"))}
    for key, rows in res.items():
        for qid, r in rows.items():
            cases.append(("ask_changed", key, qid, r["raw"], qmap[qid]))
    changed = []
    for f, key, qid, raw, q in cases:
        b, a = check(raw, q["lines"], q["hits"], False), check(raw, q["lines"], q["hits"], True)
        for k in ("meeting", "past"):
            if (b[k] or {}).get("text") != (a[k] or {}).get("text"):
                changed.append({"file": f, "key": key, "id": qid, "box": k, "before": (b[k] or {}).get("text"), "after": (a[k] or {}).get("text")})
    OUT.write_text(json.dumps({"answers": len(cases), "changed": changed}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("저장된 답", len(cases), "개, 달라진 칸", len(changed))
    for c in changed:
        print(c)


if __name__ == "__main__":
    main()
