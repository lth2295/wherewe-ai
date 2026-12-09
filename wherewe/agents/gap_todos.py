"""팀 보드에 없는 할 일 찾기 (팀 보드 빈틈 메우기 2단계, wherewe/docs/GAP_TODOS.md).

회의가 끝나고 마지막 보드가 온 뒤 한 번 돈다. 전체 발언과 보드의 결정·할 일을 주고 모델에게 "보드에 없는 할 일"을 받는다(호출 1번).
모델 답은 믿지 않고 코드가 근거·보드 중복·결정 되풀이·담당·기한을 검사한다. 남은 것은 회의록 초안의 할 일 칸에 들어간다.
"""
import json
import re

from .tools import SELF_WORDS, due_word

PROMPT_VERSION = "v3"

SYSTEM = """너는 회의록 비서야. 회의 발언 전체와 안건 보드(다른 AI 가 정리한 결정·할 일)가 주어진다.
보드가 놓친 **할 일**만 찾아 JSON 하나로 답해.

할 일이란
- 누군가 하겠다고 맡았거나, 해야 한다고 합의된 일 (담당이 아직 안 정해져도 된다)
할 일이 아닌 것 (넣지 마)
- 정한 결정 그 자체 (날짜·장소·방식·범위를 정함)
- 지난 할 일의 진행·완료 보고 (이미 했거나 하고 있다는 말, 일정이 잡혔다는 말)
- 일 자체를 미루거나 조건을 단 말 ("그건 나중에 해요", "~하면 ~해 줄게요")
- 의향·가능성만 말하고 합의되지 않은 것 ("~할까 해요", "~해도 돼요", "~해야겠죠"에 아무도 맡거나 정리하지 않음)
- 회의 자체의 진행 행위 (오늘 회의 내용 정리·공유, 단톡방 링크 공유, 다음 회의 일정)
헷갈리기 쉬운 것
- "할 일에 올려 두고 담당은 나중에 정해요"처럼 일은 해야 한다고 합의하고 **담당만** 미룬 것은 할 일이다 (owner 는 "").
- 업무 결과물을 만들거나 정리해서 공유하겠다고 맡은 일(예: 후보안을 문서로 올리기)은 회의 진행 행위가 아니라 할 일이다.

규칙
- 보드의 할 일과 같은 일은 빼. 보드의 결정을 할 일처럼 다시 적지 마.
- evidence_seqs 에는 그 할 일을 말한 줄과, 담당·기한을 말한 줄 번호를 넣어.
- owner 는 발언에 나온 사람 이름만. "제가 할게요"면 그 말을 한 사람. 안 나왔으면 "".
- due 는 발언에 나온 기한 표현 그대로(예: "수요일", "다음 주 금요일"). 안 나왔으면 "". 지어내지 마.
- task 는 짧은 명사구로 (예: "참가 신청 폼 만들기").

형식
{"todos": [{"task": "…", "owner": "…", "due": "…", "evidence_seqs": [줄 번호]}]}
없으면 {"todos": []}"""


def speaker_of(u):
    """화자 칸이 비어 있고 글이 "이름: …"이면 그 이름 (화면에서 적은 발언은 이렇게 저장된다)."""
    if u.get("speaker"):
        return u["speaker"]
    m = re.match(r"\s*([^\s:]{1,10})\s*:", u.get("text") or "")
    return m.group(1) if m else ""


def _board_lists(board):
    todos, decisions = [], []
    for a in (board or {}).get("agendas") or []:
        for t in a.get("todos") or []:
            todos.append({"task": t.get("task") or "", "owner": t.get("assigneeName") or "", "due": t.get("dueText") or "",
                          "evidenceSeqs": list(t.get("evidenceSeqs") or [])})
        for d in a.get("decisionPoints") or []:
            decisions.append({"text": d.get("decisionText") or "", "status": d.get("status"), "evidenceSeqs": list(d.get("evidenceSeqs") or [])})
    return todos, decisions


def build_user(lines, board):
    todos, decisions = _board_lists(board)
    def said(u):                                   # 글에 이미 "이름:"이 붙어 있으면 그대로, 아니면 화자를 붙인다
        t = u.get("text") or ""
        return t if (not u.get("speaker") or t.startswith(u["speaker"] + ":")) else f"{u['speaker']}: {t}"
    talk = "\n".join(f"{u['seq']}. {said(u)}" for u in lines)
    b = [f"결정: {d['text']} (근거 {d['evidenceSeqs']})" for d in decisions]
    b += [f"할 일: {t['task']} / 담당 {t['owner'] or '없음'} / 기한 {t['due'] or '없음'} (근거 {t['evidenceSeqs']})" for t in todos]
    return f"[발언]\n{talk}\n\n[안건 보드]\n" + ("\n".join(b) or "(비어 있음)")


def _parse(text):
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


def _due_ok(due, said):
    """모델이 적은 기한이 근거 글에 있나. 근거에 기한 표현이 없으면 무조건 아니다."""
    if not due or not due_word(said):
        return False
    core = re.sub(r"\s*까지(는|요|만)?$", "", due.strip())
    return bool(core) and core.replace(" ", "") in said.replace(" ", "")


def _owner_ok(owner, ev_lines):
    if not owner:
        return False
    for u in ev_lines:
        if owner in (u["text"] or "").split(":", 1)[-1] or (speaker_of(u) == owner and SELF_WORDS.search(u["text"] or "")):
            return True
    return False


def check(proposed, lines, board):
    """모델이 낸 할 일을 코드로 검사한다. (남긴 것, 뺀 것과 이유)"""
    by_seq = {u["seq"]: u for u in lines}
    btodos, decisions = _board_lists(board)
    kept, dropped = [], []
    for p in proposed or []:
        task = str(p.get("task") or "").strip()[:120]
        try:
            ev = sorted({int(s) for s in p.get("evidence_seqs") or []})
        except (TypeError, ValueError):
            ev = []
        why = None
        if not task:
            why = "할 일 글이 없음"
        elif not ev or any(s not in by_seq for s in ev):
            why = "근거 줄이 없거나 없는 줄"
        elif any(set(ev) & set(t["evidenceSeqs"]) for t in btodos):
            why = "보드 할 일과 근거가 겹침"
        elif any(set(ev) <= set(d["evidenceSeqs"]) for d in decisions if d["evidenceSeqs"]):
            why = "결정을 다시 적음"
        elif any(set(ev) & set(k["evidenceSeqs"]) for k in kept):
            why = "앞서 찾은 할 일과 근거가 겹침"
        if why:
            dropped.append({"task": task, "evidenceSeqs": ev, "why": why})
            continue
        ev_lines = [by_seq[s] for s in ev]
        said = " ".join(u["text"] or "" for u in ev_lines)
        owner, due = str(p.get("owner") or "").strip(), str(p.get("due") or "").strip()
        notes = []
        if owner and not _owner_ok(owner, ev_lines):
            notes.append(f"담당 '{owner}'이 근거에 없어 비움")
            owner = ""
        if due and not _due_ok(due, said):
            notes.append(f"기한 '{due}'이 근거에 없어 비움")
            due = ""
        kept.append({"task": task, "owner": owner, "due": due, "evidenceSeqs": ev, **({"notes": notes} if notes else {})})
    return kept, dropped


def find_gap_todos(llm, lines, board, timeout_s=40.0):
    """lines: [{seq, speaker, text}] 전체 발언, board: 마지막 안건 보드 payload.
    돌려주는 것: {"todos": 남긴 것, "dropped": 뺀 것, "proposed": 모델이 낸 수, "raw": 모델 답 원문}"""
    if not lines:
        return {"todos": [], "dropped": [], "proposed": 0, "raw": None}
    raw = llm.generate(SYSTEM, build_user(lines, board), timeout_s).text
    parsed = _parse(raw)
    if parsed is None or not isinstance(parsed.get("todos"), list):
        raise ValueError("할 일 찾기 답을 JSON 으로 읽지 못함")
    kept, dropped = check(parsed["todos"], lines, board)
    return {"todos": kept, "dropped": dropped, "proposed": len(parsed["todos"]), "raw": raw}
