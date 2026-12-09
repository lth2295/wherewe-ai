"""질문 답변 에이전트. 고정 방식(answer3)과 다른 점은 하나다: 지난 회의록을 모델이 고른 말로 여러 번 찾을 수 있다.
  - 회의 발언과 보드는 고정 방식처럼 처음부터 모두 준다 (발언 읽기 도구는 따로 없다)
  - 답의 칸 검사는 고정 방식과 같은 코드(answer3.check_answer)를 쓴다. 에이전트라고 검사를 느슨하게 하지 않는다
  - 찾기는 MAX_SEARCH 번까지. 넘으면 지금 답하라고 알려 주고, 그래도 답을 못 내면 지어내지 않고 '나오지 않았어요'로 끝낸다 (notes 에 남김)
지난 회의록을 쓸 수 없는 회의(search_fn=None)에서는 모델을 한 번만 부르는 고정 방식과 같다.
"""
import json
import pathlib

from .agent1 import _parse
from .answer3 import build_user, check_answer, prompt_text

AGENT_PROMPT = pathlib.Path(__file__).parent / "prompts" / "answer_agent_v1.md"
MAX_SEARCH = 3
TOOL = "search_past_minutes"


def _agent_prompt():
    return prompt_text() + "\n\n" + AGENT_PROMPT.read_text(encoding="utf-8").split("---", 2)[2].strip()


def _is_answer(obj):
    return isinstance(obj, dict) and any(k in obj for k in ("meeting", "past", "general"))


def answer_agent(llm, question, board_brief, lines, search_fn, timeout_s=40.0, max_search=MAX_SEARCH):
    """search_fn(query, k) -> [{title, text, ...}] 또는 None. 결과에 searches(찾은 기록)와 hits(받은 조각, [지N] 번호 순서)를 덧붙인다."""
    if search_fn is None:
        from .answer3 import answer3
        r = answer3(llm, question, board_brief, lines, [], timeout_s)
        r["searches"], r["hits"] = [], []
        return r
    system = _agent_prompt()
    hits, seen, searches, notes = [], set(), [], []
    nudges = 0
    for turn in range(max_search + 3):
        user = build_user(question, board_brief, lines, hits)
        if searches:
            user += "\n<검색기록>\n" + "\n".join(f"{i}) {s['query']!r} → {s['count']}개 (새 조각 {s['new']}개)" for i, s in enumerate(searches, 1)) + "\n</검색기록>"
        if len(searches) >= max_search:
            user += f"\n[시스템] 찾기 한도({max_search}번)예요. 지금 답 JSON을 쓰세요."
        try:
            raw = llm.generate(system, user, timeout_s).text
        except RuntimeError:
            raise
        except Exception as e:
            return {"status": "failed", "errorCode": type(e).__name__, "meeting": None, "past": None, "general": None,
                    "notes": notes, "searches": searches, "hits": hits}
        act = _parse(raw or "")
        if _is_answer(act):
            r = check_answer(raw, lines, hits)
            r["notes"] = notes + r["notes"]
            r["searches"], r["hits"] = searches, hits
            return r
        if isinstance(act, dict) and act.get("tool") == TOOL and len(searches) < max_search:
            args = act.get("args") or {}
            q = str(args.get("query") or "").strip() or question
            try:
                k = max(1, min(int(args.get("k") or 5), 5))
            except (TypeError, ValueError):
                k = 5
            try:
                found = search_fn(q, k) or []
            except Exception as e:                       # 검색이 안 되면 그때까지 찾은 것으로 답하게 한다
                notes.append(f"지난 회의록 검색에 실패함 ({type(e).__name__})")
                searches.append({"query": q, "k": k, "count": 0, "new": 0, "error": type(e).__name__})
                max_search = len(searches)
                continue
            new = 0
            for h in found:
                key = (h.get("doc"), h.get("text"))
                if key not in seen:
                    seen.add(key)
                    hits.append(h)
                    new += 1
            searches.append({"query": q, "k": k, "count": len(found), "new": new})
            continue
        nudges += 1                                          # JSON이 아니거나 모르는 도구: 한 번만 다시 부탁한다
        if nudges > 1:
            break
        user_note = "JSON 하나로만 답해 주세요"
        system = system + f"\n[시스템] 지난번 답이 형식에 맞지 않았다. {user_note}."
    r = check_answer("", lines, hits)                        # 끝내지 못했다: 빈 답 → '나오지 않았어요' (지어내지 않는다)
    r["notes"] = notes + ["에이전트가 정해진 횟수 안에 답을 끝내지 못함"] + r["notes"]
    r["searches"], r["hits"] = searches, hits
    return r
