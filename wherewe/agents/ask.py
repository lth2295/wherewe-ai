"""세 칸 답변을 한 질문으로 시험한다.
사용: python -m wherewe.agents.ask A3 "정원 기본값 얼마였죠?" --at-seq 40 --provider openai --past
--at-seq: 회의가 이 줄까지 진행된 때의 질문 (없으면 끝까지). 그때까지의 보드와 발언만 본다.
"""
import argparse, json, os, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.agents.answer3 import answer3        # noqa: E402
from wherewe.agents.agent1 import _board_brief    # noqa: E402
from wherewe.agents.run_agent1 import load_boards  # noqa: E402

SYN = ROOT / "wherewe/data/synthetic"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("meeting"); ap.add_argument("question"); ap.add_argument("--at-seq", type=int, default=0)
    ap.add_argument("--provider", default="echo", choices=["echo", "openai"]); ap.add_argument("--past", action="store_true")
    a = ap.parse_args()
    rows = [json.loads(l) for l in open(SYN / f"{a.meeting}.script.jsonl", encoding="utf-8") if '"speaker"' in l]
    now = a.at_seq or len(rows)
    lines = [{"seq": i + 1, "text": r["text"]} for i, r in enumerate(rows) if i + 1 <= now]
    boards = [b for b in load_boards(a.meeting) if (b.get("basedOnSeq") or 0) <= now]
    brief = _board_brief(boards[-1]) if boards else ""
    hits = []
    if a.past:
        from wherewe.agents.past_minutes import make_search_fn
        hits = make_search_fn(a.meeting)(a.question, 5)
    if a.provider == "openai":
        from rag.llm import make_llm
        llm, tmo = make_llm({**os.environ, "RAG_LLM_PROVIDER": "openai"})
    else:
        llm = type("Echo", (), {"generate": lambda s, sy, u, t: type("R", (), {"text": '{"meeting":{"text":"","cites":[]},"past":{"text":"","cites":[]},"general":{"text":""}}'})()})()
    r = answer3(llm, a.question, brief, lines, hits)
    print(f"[{a.meeting} · {now}번 줄까지 · 지난 회의록 {len(hits)}개 검색]")
    if r["status"] == "failed":
        print("답변 실패:", r["errorCode"]); return
    if r["meeting"]: print("회의에서는:", r["meeting"]["text"])
    if r["past"]: print("지난 회의록에서는:", r["past"]["text"])
    if r["general"]: print(f"일반 설명({r['general']['mark']}):", r["general"]["text"])
    if r["status"] == "not_found": print(r["message"])
    for n in r["notes"]: print("  (코드가", n + ")")


if __name__ == "__main__":
    main()
