"""근거 검사의 고유어 수 읽기 전·후 비교 (기준: wherewe/docs/CITATION_NUMBER_WORDS.md). 모델 호출 없음, 0원.

확인용 1: 저장된 팀 보드(eval/inputs/review_server/boards/*.json)의 결정·할 일·요약 문장을 각 회의 발언으로
          ② 와 같은 방식(verify_citation)으로 검사해, 고치기 전·후 결과가 달라진 문장을 모은다.
확인용 2: 답변 평가 다시 검사 결과(out/answer_rag/recheck_before/ 와 recheck/)에서 칸 결과가 달라진 것을 모은다.

실행: python -m wherewe.eval.citation_number_check
"""
import json
import pathlib

from wherewe.agents import tools
from wherewe.agents.agent2 import _sentences
from wherewe.agents.tools import Toolbox

ROOT = pathlib.Path(__file__).resolve().parents[2]
BOARDS = ROOT / "wherewe/eval/inputs/review_server/boards"
SYN = ROOT / "wherewe/data/synthetic"
OUT = ROOT / "out/answer_rag"
RESULT = ROOT / "wherewe/eval/results/citation_number_check.json"


def boards():
    changed, total, failed = [], 0, {"before": 0, "after": 0}
    for path in sorted(p for p in BOARDS.glob("*.json") if ".status" not in p.name):
        meeting = path.stem
        with open(SYN / f"{meeting}.script.jsonl", encoding="utf-8") as f:
            rows = [json.loads(line) for line in f if '"speaker"' in line]
        utt = [{"seq": i + 1, "text": r["text"]} for i, r in enumerate(rows)]
        board = json.load(open(path, encoding="utf-8"))
        tb = Toolbox(board, utt)
        for kind, text, ev in _sentences(board):
            if not ev:
                continue
            total += 1
            after = tb.verify_citation(claim=text, evidence_seqs=ev)
            keep = tools._with_number_forms
            tools._with_number_forms = lambda blob: blob          # 고치기 전
            try:
                before = tb.verify_citation(claim=text, evidence_seqs=ev)
            finally:
                tools._with_number_forms = keep
            failed["before"] += not before["supported"]
            failed["after"] += not after["supported"]
            if before["missing"] != after["missing"]:
                lines = [u["text"] for u in utt if u["seq"] in ev]
                changed.append({"meeting": meeting, "kind": kind, "text": text, "evidenceSeqs": ev,
                                "before": before["missing"], "after": after["missing"], "evidence": lines})
    return {"sentences": total, "unsupported": failed, "changed": changed}


def answers():
    out = []
    for before in sorted((OUT / "recheck_before").glob("*/*.json")):
        after = OUT / "recheck" / before.relative_to(OUT / "recheck_before")
        b, a = json.load(open(before, encoding="utf-8")), json.load(open(after, encoding="utf-8"))
        rows_b = {r.get("id") or r.get("qid"): r for r in (b.get("rows") or b.get("results") or [])}
        rows_a = {r.get("id") or r.get("qid"): r for r in (a.get("rows") or a.get("results") or [])}
        diff = []
        for k, rb in rows_b.items():
            ra = rows_a.get(k)
            if json.dumps(rb, ensure_ascii=False, sort_keys=True) != json.dumps(ra, ensure_ascii=False, sort_keys=True):
                diff.append({"id": k, "before": rb, "after": ra})
        out.append({"run": str(before.relative_to(OUT / "recheck_before")), "questions": len(rows_b), "changed": diff})
    return out


def main():
    res = {"boards": boards(), "answers": answers() if (OUT / "recheck_before").exists() else None}
    RESULT.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    bd = res["boards"]
    print(f"보드 문장 {bd['sentences']}개, 근거에 없는 말이 있는 문장 {bd['unsupported']['before']} → {bd['unsupported']['after']}")
    for c in bd["changed"]:
        print(f"  {c['meeting']} {c['kind']} {c['text'][:50]!r} {c['before']} → {c['after']}")
        for line in c["evidence"]:
            print(f"      근거: {line[:80]}")
    for r in res["answers"] or []:
        print(f"답변 {r['run']}: 질문 {r['questions']}개 중 달라진 것 {len(r['changed'])}개")
        for d in r["changed"]:
            print(f"  {d['id']}")
    print(f"→ {RESULT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
