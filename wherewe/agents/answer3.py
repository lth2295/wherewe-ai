"""세 칸 답변: 회의에서는 / 지난 회의록에서는 / 일반 설명, 그리고 "나오지 않았어요".
모델은 JSON 한 개를 쓰고, 코드가 칸마다 근거를 검사한다 (팀 rag/answer.py 의 규칙을 칸마다 적용).
  - meeting·past 칸: 근거 번호가 없거나 범위 밖이거나, 문장 속 숫자·「」 말이 근거 글에 없으면 그 칸을 버린다
  - general 칸: 근거가 없으니 "회의 내용이 아님" 표시를 붙여 따로 보인다
  - meeting 과 past 가 모두 비면 status = not_found ("나오지 않았어요"). general 칸만 남을 수 있다
  - cites 가 비었어도 글 안에 [회N]/[지N] 을 적었으면 그 번호를 근거로 읽는다 (같은 검사를 받는다, docs/ASK_CHANGED_DECISION.md)
  - 글에 다른 칸 표시([지1])로만 나온 번호는 이 칸의 cites 에서 뺀다
  - 글에 다른 칸 표시를 적었으면 (범위 안일 때) 그 글도 숫자·「」 검사 근거로 본다. cites 는 그대로 (R6, 같은 문서 7절)
팀 폴더(rag/prompts)는 가장 큰 번호를 자동으로 고르므로 이 프롬프트는 wherewe/ 에 따로 둔다.
"""
import json
import pathlib
import re

from .agent1 import _parse
from .tools import unsupported_tokens

PROMPTS = pathlib.Path(__file__).parent / "prompts"
PROMPT_VERSION = "v2"                   # 서버가 쓰는 판. v2: 바뀐 결정도 회의 칸에 (docs/ASK_CHANGED_DECISION.md 기준을 넘어 12-09 바꿈)
NOT_FOUND_TEXT = "이번 회의와 지난 회의록에서는 나오지 않았어요."
GENERAL_MARK = "회의 내용이 아니라 일반 설명이에요"
_INLINE = re.compile(r"\[(회|지)(\d+)\]")


def prompt_text(version=None):
    t = (PROMPTS / f"answer_3box_{version or PROMPT_VERSION}.md").read_text(encoding="utf-8")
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


def _check(box, valid, blob_of, prefix, inline_cites=True, other_valid=(), other_blob=None):
    """칸 하나를 검사한다. (통과한 칸 또는 None, 버린 이유)
    other_valid·other_blob: 다른 칸 번호 범위와 그 글 (회의 칸이면 지난 회의록 조각, 지난 회의록 칸이면 회의 발언)."""
    if not box or not (box.get("text") or "").strip():
        return None, None
    text = box["text"].strip()
    other = "지" if prefix == "회" else "회"
    cites = []
    for c in box.get("cites") or []:                        # 37, "37", "회37", "[회37]" 모두 같은 번호로 읽는다
        m = re.search(r"\d+", str(c))
        if m and not (inline_cites and other in str(c)):    # 회의 칸 cites 에 "지1" 처럼 다른 칸 번호를 적은 것은 읽지 않는다
            cites.append(int(m.group(0)))
    found = _INLINE.findall(text)
    inline = [int(n) for p, n in found if p == prefix]
    if inline_cites:
        # 회의 칸 글에 "달라 보여요 [회7][지1]" 처럼 양쪽 근거를 적고 cites 에 1 을 같이 넣은 답 (v2 개발용에서 찾음):
        # 1 은 지난 회의록 번호라 회의 1번 줄을 근거로 붙이면 틀린 근거가 된다. 글에 [지1] 로만 나온 번호는 뺀다
        only_other = {int(n) for p, n in found if p == other} - set(inline)
        cites = [c for c in cites if c not in only_other]
        if not cites:                                       # 글에는 [회7] 을 적고 cites 를 비운 답 (12-09 P4)
            cites = list(inline)
    if not cites:
        return None, "근거 번호가 없음"
    bad = [c for c in cites if c not in valid]
    bad += [n for n in inline if n not in valid]
    if bad:
        return None, f"범위 밖 번호 {sorted(set(bad))}"
    if not re.sub(r"[\s.,·]", "", _INLINE.sub("", text)):    # "[회7]" 처럼 근거 표시만 있고 할 말이 없는 칸 (12-09 E2E 5차)
        return None, "글 없이 근거 번호만 있음"
    blob = blob_of(cites)
    if inline_cites and other_blob:
        # 회의 칸 "지난 회의의 3층 대회의실과 달라 보여요 [회7][지1]" 의 '3층' 은 [지1] 에 있다 (12-09 E2E 6차 실행 69).
        # 글에 적은 다른 칸 표시의 글도 근거로 본다. 근거 번호(cites)에는 넣지 않는다
        cross = sorted({int(n) for p, n in found if p == other and int(n) in other_valid})
        if cross:
            blob += " " + other_blob(cross)
    _, missing = unsupported_tokens(_INLINE.sub("", text), blob)     # [회1] 같은 근거 표시는 발언 글이 아니다
    if missing:
        return None, f"근거 글에 없는 말 {missing}"
    return {"text": text, "cites": sorted(set(cites))}, None


def answer3(llm, question, board_brief, lines, past_hits, timeout_s=40.0):
    """lines: [{seq,text}] 지금까지의 발언. past_hits: [{title,text,...}] 지난 회의록 검색 결과(없으면 빈 목록)."""
    user = build_user(question, board_brief, lines, past_hits)
    try:
        raw = llm.generate(prompt_text(), user, timeout_s).text
    except RuntimeError:
        raise
    except Exception as e:
        return {"status": "failed", "errorCode": type(e).__name__, "meeting": None, "past": None, "general": None, "notes": []}
    return check_answer(raw, lines, past_hits)


def check_answer(raw, lines, past_hits, inline_cites=True):
    """모델이 쓴 JSON 글을 칸마다 검사해 결과로 만든다. 고정 방식(answer3)과 에이전트 방식이 같은 검사를 쓴다.
    raw 는 결과에 그대로 남긴다 (칸을 왜 버렸는지 나중에 원문으로 본다)."""
    obj = _parse(raw or "") or {}
    seqmap = {u["seq"]: u["text"] for u in lines}
    meeting_valid, past_valid = set(seqmap), set(range(1, len(past_hits) + 1))
    meeting_blob = lambda cs: " ".join(seqmap[c] for c in cs)
    past_blob = lambda cs: " ".join(f"{past_hits[c - 1].get('title', '')} {past_hits[c - 1].get('text', '')}" for c in cs)   # 제목(회의 이름·날짜)도 모델에 보인 근거다
    meeting, n1 = _check(obj.get("meeting"), meeting_valid, meeting_blob, "회", inline_cites, past_valid, past_blob)
    past, n2 = _check(obj.get("past"), past_valid, past_blob, "지", inline_cites, meeting_valid, meeting_blob)
    g = (obj.get("general") or {}).get("text", "").strip()
    general = {"text": g, "mark": GENERAL_MARK} if g else None
    notes = [f"{k} 칸을 버림: {n}" for k, n in (("meeting", n1), ("past", n2)) if n]
    status = "answered" if (meeting or past) else "not_found"
    return {"status": status, "meeting": meeting, "past": past, "general": general, "notes": notes,
            "message": None if status == "answered" else NOT_FOUND_TEXT, "raw": raw}
