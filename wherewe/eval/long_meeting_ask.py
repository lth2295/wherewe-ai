"""긴 실제 회의(358줄)에서 세 칸 답변 (docs/LONG_MEETING_ASK.md). 서버와 같은 answer3 를 발언 전체로 부른다. 요금 발생 (승인 뒤).

  python -m wherewe.eval.long_meeting_ask        → wherewe/eval/results/long_meeting_ask.json
"""
import json
import pathlib
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "wherewe/eval/results/long_meeting_ask.json"


def main():
    from wherewe.agents.answer3 import answer3, build_user
    from wherewe.api.real_ai import _Counting
    from wherewe.team_api import make_llm
    lines = [{"seq": i + 1, "text": t} for i, (_, t) in
             enumerate(json.loads((ROOT / "wherewe/data/real/changwon_20240613_session.json").read_text())["meetings"][0]["lines"])]
    qs = json.loads((ROOT / "wherewe/data/real/changwon_session_questions.json").read_text())["questions"]
    base, timeout = make_llm(RAG_LLM_PROVIDER="openai")
    rows = []
    for q in qs:
        llm = _Counting(base)
        t = time.time()
        r = answer3(llm, q["question"], "", lines, [], max(timeout, 60.0))
        dt = round(time.time() - t, 2)
        meet = (r.get("meeting") or {})
        rows.append({"id": q["id"], "part": q["part"], "question": q["question"], "gold": q["answer"], "goldLines": q["lines"],
                     "meeting": meet.get("text", ""), "cites": meet.get("cites", []), "notes": r.get("notes"),
                     "seconds": dt, "inputTokens": llm.input_tokens, "outputTokens": llm.output_tokens, "calls": llm.calls})
        print(q["id"], q["part"], f"{dt}s", llm.input_tokens, "|", meet.get("text", "")[:120], meet.get("cites"))
    usd = round(sum(r["inputTokens"] for r in rows) * 0.10 / 1e6 + sum(r["outputTokens"] for r in rows) * 0.50 / 1e6, 5)
    OUT.write_text(json.dumps({"lines": len(lines), "promptChars": len(build_user("", "", lines, [])), "usd": usd, "rows": rows},
                              ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("비용", usd, "→", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
