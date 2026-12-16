"""마무리 ② — 회의가 끝나면 확인 목록(review list)을 만든다. 문장은 쓰지 않는다 (팀 minutes 코드가 쓴다).

방식: 파이프라인. 코드가 직접 부르는 도구는 호출 상한(12)에 세지 않는다 (상한은 모델이 고르는 에이전트 방식용). 코드가 모으고(근거 확인, 빈 담당·기한, ①의 보류, 약한 합의), 모델은 두 곳에만 쓴다.
  1) 결정이 지난 회의록과 달라 보이는지 (검색 결과가 근거. 검색에 안 나온 줄은 근거가 못 된다)
  2) 지난 회의의 할 일이 오늘 어떻게 됐는지 (끝남 / 이어서 / 담당 정해짐 / 언급 없음)
항목 종류: conflict, open_todo, held, citation, weak, carry_over
같은 할 일을 가리키는 open_todo·carry_over 는 저장 전에 하나로 묶는다 (merge_same_todo).
"""
import json
import re

from .agent1 import _parse
from .tools import CONFLICT_PHRASE, decision_echo

MAX_DECISION_SEARCHES = 6

JUDGE_PAST = """회의가 끝났어. 오늘 정한 결정들이 지난 회의록과 달라 보이는지 봐. 설명 없이 JSON 하나.
{"conflicts": [{"decision": 결정 번호, "text": "지난 회의에서는 ~였는데 이번에는 ~로 나와 달라 보여요", "past_ref": "검색 결과의 줄을 글 그대로", "evidence_seqs": [오늘 줄 번호]}]}
- 값(숫자·날짜·선택)이 다를 때만. 같은 방향이거나 더 구체해진 것은 충돌이 아니야. 모호하면 알리지 마.
- 글에 "달라 보여요" 를 써. 어느 쪽이 맞다고 정하지 마. past_ref 는 반드시 검색 결과에 있는 글이야.
없으면 {"conflicts": []}"""

JUDGE_CARRY = """지난 회의에서 정한 할 일 목록과 오늘 회의 발언 전체를 보고, 할 일마다 오늘 어떻게 됐는지 골라. 설명 없이 JSON 하나.
{"items": [{"todo": "지난 할 일 글 그대로", "state": "done" | "ongoing" | "assigned" | "not_mentioned", "evidence_seqs": [줄 번호]}]}
- done: 끝났다고 보고됨 / ongoing: 아직 하는 중이거나 이어서 하기로 함 / assigned: 담당이 새로 정해짐 / not_mentioned: 오늘 언급 없음
- 근거 줄 번호는 발언에 실제로 있는 번호만."""


NOT_DECIDED = re.compile(r"정해지지\s*않|정하지\s*(않|못)|결정되지\s*않|결정하지\s*(않|못)|결론[이은]?\s*(나지|안\s*나)|미정|미결")
DECIDED_WORDS = re.compile(r"기로\s*(했|함|하였)|로\s*정했|결정했|확정했")


def weak_items(board, fixes=True):
    """합의가 약한 결정 후보 (docs/REVIEW_UNDECIDED.md).
    DECISION_CHECK(결정으로 보이지만 확신이 낮음)는 올린다. UNDECIDED 는 글이 '아직 정해지지 않았다'는 말이면 올리지 않는다
    (결정이 없다는 것은 안건 상태 '미완료'가 이미 보여 준다). 글에 결정 말('하기로 했')이 있는데 팀 보드가 미결로 둔 것은 올린다
(가상 F4: '…하기로 했으며 … 다만 담당자는 아직 정해지지 않았어요').
    fixes=False 는 고치기 전 규칙(결정이 아닌 후보 모두)."""
    out = []
    for a in board.get("agendas", []):
        for d in a.get("decisionPoints", []):
            st, text = d["status"], d.get("decisionText") or ""
            if st == "DECIDED":
                continue
            why = f"합의가 약함({st})"
            if fixes and st == "UNDECIDED":
                if NOT_DECIDED.search(text) and not DECIDED_WORDS.search(text):
                    continue
                why = "결정처럼 적혔지만 팀 보드가 미결로 둠"
            out.append({"kind": "weak", "target": text, "why": why, "evidenceSeqs": d["evidenceSeqs"]})
    return out


def _sentences(board):
    """(종류, 글, 근거 줄) — 근거가 달린 문장만"""
    for a in board.get("agendas", []):
        for d in a.get("decisionPoints", []):
            yield "decision", d["decisionText"], d["evidenceSeqs"]
        for t in a.get("todos", []):
            yield "todo", t["task"], t["evidenceSeqs"]
        for s in a.get("summary", []):
            yield "summary", s["text"], s["evidenceSeqs"]


def prev_todos(minutes_path):
    """지난 회의록의 '할 일' 줄들 (확정 회의록 칸). 없으면 빈 목록."""
    if not minutes_path:
        return []
    m = json.load(open(minutes_path, encoding="utf-8"))
    for sec in m["sections"]:
        if sec["title"] == "할 일":
            return [re.sub(r"^-\s*", "", l).strip() for l in sec["content"].splitlines() if l.strip() and "해당 내용 없음" not in l]
    return []


TODO_KINDS = ("open_todo", "carry_over")      # 오늘 보드의 할 일 하나를 가리키는 항목 종류


def _todo_of(ev, todos):
    """근거 줄이 가장 많이 겹치는 오늘 할 일의 번호. 안 겹치거나 둘 이상이 똑같이 겹치면 None (묶지 않는다)."""
    scores = sorted(((len(set(ev) & t), i) for i, t in enumerate(todos)), reverse=True)
    if not scores or scores[0][0] == 0 or (len(scores) > 1 and scores[1][0] == scores[0][0]):
        return None
    return scores[0][1]


def merge_same_todo(items, board, carry_lines=True):
    """같은 할 일을 가리키는 항목(①의 빈 담당 알림 + 지난 할 일 이어서 진행 등)을 하나로 묶는다. 모델 호출 없음.
    같은 할 일 = 근거 줄이 오늘 보드의 같은 할 일과 가장 많이 겹침. 보드에서 가를 수 없으면 근거 줄이 똑같은 open_todo 끼리만 같음.
    먼저 나온 항목을 남기고(종류·글 그대로),
    뒤 항목의 이유는 why 에 붙이고 근거 줄은 합친다. 뒤 항목의 종류는 alsoKinds 에 남긴다 (평가 채점용).
    carry_lines: 오늘 보드의 어느 할 일과도 안 겹치는 지난 할 일 이어서의 근거 줄이 앞서 나온 빈 담당 알림과 똑같으면 같은 것으로 보고,
    지난 할 일(담당·기한이 적힌 기록)을 앞에 보인다. 이어서끼리는 묶지 않는다 (wherewe/docs/REVIEW_CARRY_MERGE.md)."""
    todos = [set(t.get("evidenceSeqs") or []) for a in board.get("agendas", []) for t in a.get("todos", [])]
    out, first = [], {}
    for it in items:
        k = None
        if it["kind"] in TODO_KINDS:
            ev = it.get("evidenceSeqs") or []
            k = _todo_of(ev, todos)
            if k is None and ev and it["kind"] == "open_todo":   # 보드에 없는 할 일이라도 근거 줄이 똑같은 빈 담당 알림은 같은 것
                k = ("same_lines", tuple(sorted(ev)))         # (지난 할 일 둘이 같은 줄을 근거로 들면 글이 사라지므로 carry_over 는 안 묶음)
            elif k is None and ev and carry_lines and not any(set(ev) & t for t in todos) and ("same_lines", tuple(sorted(ev))) in first:
                m = out[first[("same_lines", tuple(sorted(ev)))]]
                if m["kind"] == "open_todo":                 # 빈 담당 알림 그룹에만 들어간다. 지난 할 일이 앞에 온다
                    also = [k2 for k2 in m.get("alsoKinds", []) if k2 != "carry_over"]
                    m.update({"kind": "carry_over", "target": it["target"], "why": it["why"] + " · " + m["why"],
                              "evidenceSeqs": sorted(set(m["evidenceSeqs"]) | set(ev)), "alsoKinds": also + ["open_todo"]})
                    continue
        if k is None or k not in first:
            if k is not None:
                first[k] = len(out)
            out.append(dict(it))
            continue
        m = out[first[k]]
        if it["why"] not in m["why"]:
            m["why"] += " · " + it["why"]
        m["evidenceSeqs"] = sorted(set(m["evidenceSeqs"]) | set(it["evidenceSeqs"]))
        if it["kind"] != m["kind"] and it["kind"] not in m.setdefault("alsoKinds", []):
            m["alsoKinds"].append(it["kind"])
    return out


def _held_from_line(key, tb):
    """보류 키(todo@줄번호)가 마지막 보드에 없을 때(보드가 바뀜) 그 줄의 발언으로 보이게 한다. 못 찾으면 None."""
    m = re.fullmatch(r"todo@(\d+)", key or "")
    u = next((u for u in tb.utterances if m and u["seq"] == int(m.group(1))), None)
    return {"task": f"발언 {u['seq']}번에서 나온 할 일: {u['text'][:50]}", "evidenceSeqs": [u["seq"]]} if u else None


FIELD_NAME = {"owner": "담당", "due": "기한"}


def late_board_item(al, todos):
    """보드보다 먼저 읽은 창(scan@)의 빈 담당·기한 알림을 마지막 보드로 다시 맞춘다 (docs/SCAN_BEFORE_BOARD.md).
    마지막 보드에 근거 줄이 가장 많이 겹치는 할 일이 하나로 정해지면, 그 할 일에 채워진 칸은 빈칸에서 뺀다.
    돌려주는 값: 그대로 쓸 것이면 False, 빼야 하면 None, 고친 항목이면 dict."""
    if al.get("kind") != "missing_owner_or_due" or not str(al.get("itemId") or "").startswith("scan@"):
        return False
    k = _todo_of(al.get("evidenceSeqs") or [], [set(t.get("evidenceSeqs") or []) for t in todos])
    if k is None:
        return False
    t = todos[k]
    missing = [m for m in (al.get("missing") or ["owner", "due"]) if m in FIELD_NAME]
    filled = {"owner": t.get("assigneeName"), "due": t.get("dueText")}
    left = [m for m in missing if not filled[m]]
    if not left:
        return None
    names = "·".join(FIELD_NAME[m] for m in left)
    reason = (al.get("reason") or "").strip()
    reason = "" if "보드" in reason or left != missing else f": {reason}"     # '보드에 없다'는 그때만 맞는 말, 칸이 줄었으면 이유도 낡음
    return {"kind": "open_todo", "target": al["text"] if left == missing else f"{t['task']} — {names}이 비어 있어요",
            "why": f"①이 회의 중 알림(보드보다 먼저 읽음){reason} · 회의 끝 보드 할 일 「{t['task']}」의 {names} 비어 있음",
            "evidenceSeqs": al["evidenceSeqs"]}


def review(tb, llm, a1=None, prev_minutes=None, timeout_s=40.0, past_todos=None, merge=True, fixes=True, carry_lines=True, late_board=True):
    """확인 목록을 만들어 tb.review_list 에 저장한다. a1 은 ①의 결과(JSON dict)이거나 None.
    지난 회의 할 일은 past_todos(글 목록)를 주면 그것을, 아니면 prev_minutes(확정 회의록 파일)에서 읽는다.
    merge=False 는 평가에서 묶기 전 목록을 볼 때만 쓴다.
    fixes=False 는 평가 2차(docs/REVIEW_SERVER_EVAL_2.md 1절)에서 고치기 전 규칙과 비교할 때만 쓴다. 모델 답은 같고 코드 단계만 다르다.
      1) ①이 알린 빈 담당을 "결정을 다시 적은 할 일"이라는 이유로 다시 거르지 않는다 (①의 판단을 따름)
      2) 충돌의 오늘 근거 줄이 그 결정의 근거 줄과 하나도 겹치지 않으면 버린다
      3) 보류 키의 할 일이 마지막 보드에 없으면(보드가 바뀌어 사라짐) 올리지 않는다
    carry_lines=False 는 같은 줄의 빈 담당·이어서 묶기 전과 비교할 때만 쓴다 (merge_same_todo).
    late_board=False 는 보드보다 먼저 읽은 창의 알림을 마지막 보드로 다시 맞추기 전과 비교할 때만 쓴다 (late_board_item)."""
    tb.scope, tb.now_seq = "agent2", 0                       # 회의가 끝났으니 전체를 본다
    tb.calls["agent2"] = 0
    board, items, calls = tb.board, [], {"llm": 0, "errors": 0}

    def ask(system, user):
        for _ in range(2):
            calls["llm"] += 1
            try:
                return llm.generate(system, user, timeout_s).text
            except RuntimeError:
                raise
            except Exception:
                pass
        calls["errors"] += 1
        return None

    # 1) 코드로 모으는 것
    todo_list = [(t, decision_echo(t, a)) for a in board.get("agendas", []) for t in a.get("todos", [])]
    echo_ids = {t["id"] for t, e in todo_list if e and t.get("id")}

    def on_echo(ev):                                         # 근거 줄이 가리키는 오늘 할 일이 결정을 다시 적은 것인가
        k = _todo_of(ev, [set(t.get("evidenceSeqs") or []) for t, _ in todo_list])
        return k is not None and todo_list[k][1]

    if a1 is None:                                           # ①의 기록이 없으면 빈 담당·기한을 전부 올린다 (결정을 다시 적은 할 일은 뺌)
        for it in tb.get_open_items().get("items", []):
            if it["id"] in echo_ids:
                continue
            items.append({"kind": "open_todo", "target": it["task"], "why": f"{'·'.join(it['missing'])} 비어 있음", "evidenceSeqs": it["evidenceSeqs"]})
    else:                                                    # ①이 알렸거나 보류한 것만 올린다. ①이 '안 함'으로 거른 것은 다시 올리지 않는다
        for al in a1.get("alerts", []):
            kind = "conflict" if al["kind"] == "conflict" else "open_todo"
            if not fixes and kind == "open_todo" and on_echo(al.get("evidenceSeqs") or []):   # 고치기 전: 결정을 다시 적은 할 일의 빈 담당 알림은 거른다
                continue
            late = late_board_item(al, [t for t, _ in todo_list]) if (fixes and late_board) else False
            if late is None:                                 # 회의 안에서 보드가 빈칸을 채움
                continue
            if late:
                items.append(late)
                continue
            items.append({"kind": kind, "target": al["text"], "why": "①이 회의 중 알림: " + al["reason"], "evidenceSeqs": al["evidenceSeqs"]})
        by_key = {}
        for a in board.get("agendas", []):
            for t in a.get("todos", []):
                if t["evidenceSeqs"]:
                    by_key[f"todo@{min(t['evidenceSeqs'])}"] = t
            for d in a.get("decisionPoints", []):           # 결정 후보 키(dp@번호)도 글로 보이게 한다
                by_key[f"dp@{d['decisionPointId']}"] = {"task": d.get("decisionText") or d.get("text") or f"dp@{d['decisionPointId']}",
                                                        "evidenceSeqs": d.get("evidenceSeqs") or []}
        for key in a1.get("held", []):
            if fixes and key not in by_key:                 # 보드에서 사라진 할 일: 발언 줄을 할 일처럼 보이지 않는다
                continue
            t = by_key.get(key) or _held_from_line(key, tb)
            items.append({"kind": "held", "target": t["task"] if t else key, "why": "①이 보류한 채 회의가 끝남", "evidenceSeqs": t["evidenceSeqs"] if t else []})
    items.extend(weak_items(board, fixes))
    for kind, text, ev in _sentences(board):
        if not ev:
            continue
        v = tb.verify_citation(claim=text, evidence_seqs=ev)
        if v.get("ok") and not v["supported"]:
            items.append({"kind": "citation", "target": text[:60], "why": f"근거 줄에 없는 말: {v['missing']}", "evidenceSeqs": ev})

    # 2) 모델: 결정과 지난 회의록
    decisions = [(d["decisionText"], d["evidenceSeqs"]) for a in board.get("agendas", []) for d in a.get("decisionPoints", []) if d["status"] == "DECIDED"]
    if decisions and tb.search_fn is not None:
        found = []
        for i, (text, ev) in enumerate(decisions[:MAX_DECISION_SEARCHES]):
            hits = tb.search_past_minutes(query=text, k=3).get("hits", [])
            found.append({"decision": i, "text": text, "hits": hits})
        if any(f["hits"] for f in found):
            raw = ask(JUDGE_PAST, json.dumps(found, ensure_ascii=False)[:4000])
            for c in (_parse(raw or "") or {}).get("conflicts") or []:
                ref, txt = (c.get("past_ref") or "").strip(), c.get("text", "")
                ev = [s for s in c.get("evidence_seqs") or [] if s in tb._seq_map()]
                d = c.get("decision")
                d = int(d) if isinstance(d, str) and d.strip().isdigit() else d     # 모델이 "0" 처럼 글로 줄 때
                if fixes and not (isinstance(d, int) and 0 <= d < len(found) and set(ev) & set(decisions[d][1])):
                    continue                                 # 오늘 근거 줄이 그 결정과 상관없음
                if CONFLICT_PHRASE in txt and ref and any(ref in t for t in tb.seen_past) and ev:    # 코드가 근거를 다시 확인
                    items.append({"kind": "conflict", "target": txt, "why": f"지난 회의록: {ref}", "evidenceSeqs": ev})

    # 3) 모델: 지난 회의의 할 일
    past = list(past_todos) if past_todos is not None else prev_todos(prev_minutes)
    if past:
        body = "\n".join(f"[{u['seq']}] {u['text']}" for u in tb.utterances)
        raw = ask(JUDGE_CARRY, "[지난 회의 할 일]\n" + "\n".join(f"- {t}" for t in past) + "\n\n[오늘 발언]\n" + body)
        for it in (_parse(raw or "") or {}).get("items") or []:
            ev = [s for s in it.get("evidence_seqs") or [] if s in tb._seq_map()]
            if it.get("state") == "ongoing" and ev:
                items.append({"kind": "carry_over", "target": it.get("todo", ""), "why": "지난 회의 할 일을 이어서 진행 중", "evidenceSeqs": ev})

    if merge:
        items = merge_same_todo(items, board, carry_lines=carry_lines)
    res = tb.save_review_list(items=items) if items else {"ok": True, "count": 0}
    return {"items": tb.review_list, "llmCalls": calls["llm"], "modelErrors": calls["errors"], "saved": res}
