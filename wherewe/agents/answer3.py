"""세 칸 답변: 회의에서는 / 지난 회의록에서는 / 일반 설명, 그리고 "나오지 않았어요".
모델은 JSON 한 개를 쓰고, 코드가 칸마다 근거를 검사한다 (팀 rag/answer.py 의 규칙을 칸마다 적용).
  - meeting·past 칸: 근거 번호가 없거나 범위 밖이거나, 문장 속 숫자·「」 말이 근거 글에 없으면 그 칸을 버린다
  - general 칸: 근거가 없으니 "회의 내용이 아님" 표시를 붙여 따로 보인다
  - meeting 과 past 가 모두 비면 status = not_found ("나오지 않았어요"). general 칸만 남을 수 있다
팀 폴더(rag/prompts)는 가장 큰 번호를 자동으로 고르므로 이 프롬프트는 wherewe/ 에 따로 둔다.
"""
import json
import pathlib
import re

from .agent1 import _parse
from .tools import unsupported_tokens

PROMPT = pathlib.Path(__file__).parent / "prompts" / "answer_3box_v1.md"
NOT_FOUND_TEXT = "이번 회의와 지난 회의록에서는 나오지 않았어요."
GENERAL_MARK = "회의 내용이 아니라 일반 설명이에요"
_INLINE = re.compile(r"\[(회|지)(\d+)\]")


def _prompt():
    t = PROMPT.read_text(encoding="utf-8")
    return t.split("---", 2)[2].strip()


def _q(text):
    return str(text).replace("<", "‹").replace(">", "›")


def build_user(question, board_brief, lines, hits):
    parts = ["<회의>", "[보드]\n" + (board_brief or "(비어 있음)"), "[발언]"]
    parts += [f"[회{u['seq']}] {_q(u['text'])}" for u in lines]
    parts.append("</회의>")
    parts.append("<지난회의록>")
    parts += [f"[지{i}] ({_q(h.get('title', ''))}) {_q(h.get('text', ''))}" for i, h in enumerate(hits, 1)]
    parts += ["</지난회의록>", f"<질문>\n{_q(question)}\n</질문>"]
    return "\n".join(parts)


def _check(box, valid, blob_of, prefix):
    """칸 하나를 검사한다. (통과한 칸 또는 None, 버린 이유)"""
    if not box or not (box.get("text") or "").strip():
        return None, None
    text = box["text"].strip()
    cites = []
    for c in box.get("cites") or []:                        # 37, "37", "회37", "[회37]" 모두 같은 번호로 읽는다
        m = re.search(r"\d+", str(c))
        if m:
            cites.append(int(m.group(0)))
    if not cites:
        return None, "근거 번호가 없음"
    bad = [c for c in cites if c not in valid]
    inline = [int(n) for p, n in _INLINE.findall(text) if p == prefix]
    bad += [n for n in inline if n not in valid]
    if bad:
        return None, f"범위 밖 번호 {sorted(set(bad))}"
    _, missing = unsupported_tokens(_INLINE.sub("", text), blob_of(cites))     # [회1] 같은 근거 표시는 발언 글이 아니다
    if missing:
        return None, f"근거 글에 없는 말 {missing}"
    return {"text": text, "cites": sorted(set(cites))}, None


def answer3(llm, question, board_brief, lines, past_hits, timeout_s=40.0):
    """lines: [{seq,text}] 지금까지의 발언. past_hits: [{title,text,...}] 지난 회의록 검색 결과(없으면 빈 목록)."""
    user = build_user(question, board_brief, lines, past_hits)
    try:
        raw = llm.generate(_prompt(), user, timeout_s).text
    except RuntimeError:
        raise
    except Exception as e:
        return {"status": "failed", "errorCode": type(e).__name__, "meeting": None, "past": None, "general": None, "notes": []}
    return check_answer(raw, lines, past_hits)


def check_answer(raw, lines, past_hits):
    """모델이 쓴 JSON 글을 칸마다 검사해 결과로 만든다. 고정 방식(answer3)과 에이전트 방식이 같은 검사를 쓴다."""
    obj = _parse(raw or "") or {}
    seqmap = {u["seq"]: u["text"] for u in lines}
    meeting, n1 = _check(obj.get("meeting"), set(seqmap), lambda cs: " ".join(seqmap[c] for c in cs), "회")
    past, n2 = _check(obj.get("past"), set(range(1, len(past_hits) + 1)),
                      lambda cs: " ".join(f"{past_hits[c - 1].get('title', '')} {past_hits[c - 1].get('text', '')}" for c in cs), "지")   # 제목(회의 이름·날짜)도 모델에 보인 근거다
    g = (obj.get("general") or {}).get("text", "").strip()
    general = {"text": g, "mark": GENERAL_MARK} if g else None
    notes = [f"{k} 칸을 버림: {n}" for k, n in (("meeting", n1), ("past", n2)) if n]
    status = "answered" if (meeting or past) else "not_found"
    return {"status": status, "meeting": meeting, "past": past, "general": general, "notes": notes,
            "message": None if status == "answered" else NOT_FOUND_TEXT}
