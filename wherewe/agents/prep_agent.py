"""회의 준비 조사: 지난 할 일·미룬 주제가 지금 어떻게 됐는지 하나씩 알아보고 다음 회의 안건을 제안한다 (docs/PREP_AGENT.md).

같은 입력·같은 검사로 두 방식을 만든다.
  agent  모델이 도구(찾기·줄 읽기·회의록 읽기)를 골라 쓰고 결론을 낸다. 코드가 결론을 돌려보내면 이유를 보고 더 알아본다
  fixed  코드가 한 번 찾고 단서 둘레 줄을 모아 모델에 한 번 묻는다. 결론이 검사에 걸리면 "확인 필요"
그리고 비교용으로 links(색인 연결의 마지막 상태, 모델 없음), all(뒤 회의 발언 전부를 한 번에)이 있다.

모델은 상태와 근거 줄만 정한다. 사람이 안건에 넣기 전에는 아무것도 바뀌지 않는다.
hist 는 meeting_rag/history.py 의 History (시험에서는 같은 메서드를 가진 가짜).
"""
import copy
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date

from .agent1 import _parse
from .tools import unsupported_tokens

PROMPT_VERSION = "p2"        # p1 → p2: 말 없음의 뜻, 할 일로 넘어간 주제 (docs/PREP_AGENT.md 13절)
MAX_TURNS = 7                # 항목 하나에 모델을 부르는 횟수 상한 (= 도구 호출 상한)
MAX_ITEMS = 20               # 한 번에 조사하는 항목 수. 최근 회의 것부터
MIN_SEARCHES = 2             # 에이전트가 "말 없음"이라고 하려면 서로 다른 말로 찾아본 횟수
MAX_READ = 12

DONE, OPEN, CHANGED, SILENT, CHECK, FIRST = "끝남", "안 끝남", "바뀜", "말 없음", "확인 필요", "처음 확인"
MODEL_STATUSES = (DONE, OPEN, CHANGED, SILENT)
CLOSED = (DONE, CHANGED)
LINK_WORD = {"done": "끝났다는 보고", "ongoing": "진행 중이라는 보고", "assigned": "담당·기한을 정한 말", "cancelled": "안 하기로 한 말",
             "again": "이 주제를 다시 미룬 말"}
FROM_LINK = {"done": DONE, "ongoing": OPEN, "assigned": OPEN, "cancelled": CHANGED, "again": OPEN}

RULES = """[상태]
- 끝남: 그 일을 했다는 보고가 있다. 미룬 주제라면 뒤 회의에서 정해졌거나(하지 않기로 정한 것 포함) 누가 맡은 할 일로 넘어갔다(그 할 일이 아직 안 끝났어도 주제는 끝남).
- 안 끝남: 진행 중이거나, 담당만 정해졌거나, 끝났다고 했다가 다시 해야 하거나, 주제를 또 미뤘다.
- 바뀜: 그 일을 하지 않기로 했거나, 다른 일로 바뀌어 원래 일은 필요 없어졌다.
- 말 없음: 뒤 회의 어디에서도 이 일에 대한 말이 한 번도 나오지 않았다. 한 번이라도 나왔으면 말 없음이 아니다.

[규칙]
- 이 일에 대해 가장 나중에 한 말이 지금 상태다. 끝났다고 한 뒤로 아무 말이 없으면 그대로 끝남이다. 끝났다고 했어도 뒤에서 다시 해야 한다고 했으면 안 끝남.
- 이름이 비슷한 다른 일과 헷갈리지 마. 준비 단계(견적 받기)가 끝난 것과 본 일(주문하기)이 끝난 것은 다르다.
- 같은 일을 다른 말로 부를 수 있다.
- evidence 는 상태를 말해 주는 뒤 회의의 발언 줄 [회의 번호, 줄 번호]. 실제로 본 줄만 써. 말 없음이면 [].
- reason 은 한 문장. 담당·날짜를 지어내지 마. "~라고 했어요", "~라는 말이 나왔어요"처럼 써.
- agenda 는 다음 회의에서 이것을 다룰 안건 이름 (25자 안쪽, 예: "에코백 주문 어떻게 됐는지"). 끝남·바뀜이면 ""."""

AGENT_SYSTEM = """너는 다음 회의를 준비하는 조사원이야. 지난 회의에서 나온 할 일이나 미룬 주제 하나를 받아, 그 뒤 회의 기록을 찾아 읽고 지금 어떻게 됐는지 알아내.

""" + RULES + """

[도구] (한 번에 하나만)
- search_meetings(query): 뒤 회의들의 발언·결정·할 일에서 찾는다
- read_lines(meeting, from, to): 그 회의의 발언 줄을 읽는다 (한 번에 최대 12줄)
- get_minutes(meeting): 그 회의의 회의록을 읽는다
- conclude(status, evidence, reason, agenda): 결론을 낸다

[하는 법]
- 단서만으로 분명하면 바로 conclude 해. 단서가 없거나, 다른 일 얘기 같거나, 단서가 서로 다르면 찾아보고 앞뒤 줄을 읽어 확인해.
- 끝났다는 보고를 읽었으면, 뒤에서 뒤집은 말이 있는지 많아야 한 번만 더 찾아보고 끝내.
- 찾아서 안 나오면 다른 말로 바꿔 찾아. "말 없음"은 서로 다른 말로 두 번 이상 찾아본 뒤에만 낼 수 있어.
- 도구는 모두 합쳐 7번까지.

[답하는 방식] 매번 JSON 객체 하나만.
{"tool": "search_meetings", "args": {"query": "에코백 주문"}}
{"tool": "read_lines", "args": {"meeting": 3, "from": 2, "to": 8}}
{"tool": "conclude", "args": {"status": "안 끝남", "evidence": [[3, 4]], "reason": "…", "agenda": "…"}}"""

FIXED_SYSTEM = """너는 다음 회의를 준비하는 조사원이야. 지난 회의에서 나온 할 일이나 미룬 주제 하나와, 그 뒤 회의에서 찾은 기록을 받아 지금 어떻게 됐는지 판단해.

""" + RULES + """

[답하는 방식] JSON 객체 하나만.
{"status": "안 끝남", "evidence": [[3, 4]], "reason": "…", "agenda": "…"}"""

ALL_SYSTEM = """너는 다음 회의를 준비하는 조사원이야. 지난 회의에서 나온 할 일·미룬 주제 목록과 회의 발언 전체를 받아, 항목마다 지금 어떻게 됐는지 판단해.
항목이 처음 나온 회의보다 뒤 회의의 말만 근거로 써.

""" + RULES + """

[답하는 방식] JSON 객체 하나만. 모든 항목을 빠짐없이.
{"items": [{"id": "i1", "status": "안 끝남", "evidence": [[3, 4]], "reason": "…", "agenda": "…"}]}"""

_SURE = re.compile(r"확정(됐|되었|했)|결정(됐|되었|했)")


# ---- 입력 글 ----
def _day(d):
    return f"{d.month}월 {d.day}일" if isinstance(d, date) else (d or "")


def describe(it):
    kind = "할 일" if it.kind == "todo" else "미룬 주제"
    extra = f" (담당 {it.owner or '미정'}, 기한 {_day(it.due) or '미정'})" if it.kind == "todo" else ""
    return f"{kind}: {it.text}{extra} / {it.meeting}번 회의에서 나옴"


def _hint_lines(it):
    return "\n".join(f"- {h['meeting']}번 회의 {h['seq']}줄 ({LINK_WORD.get(h['status'], h['status'])}일 수 있음) {h['text']}" for h in it.hints) or "- 없음"


def _meeting_list(hist, after):
    return "\n".join(f"- {m['n']}번 회의 {m['date']} {m['title']}" for m in hist.meetings if m["n"] > after)


def brief(hist, it):
    return f"[조사할 것]\n{describe(it)}\n\n[뒤 회의]\n{_meeting_list(hist, it.meeting)}\n\n[단서: 색인이 이어 둔 뒤 회의 발언. 틀릴 수 있음]\n{_hint_lines(it)}"


def _hits_text(hits):
    name = {"talk": "발언", "decision": "회의록", "todo": "회의록", "topic": "미룬 주제"}
    return "\n".join(f"- {h['meeting']}번 회의 " + (f"{'·'.join(map(str, h['seqs']))}줄 " if h["seqs"] else "") + f"({name.get(h['kind'], h['kind'])}) {h['text']}"
                     for h in hits) or "- 찾은 것이 없음"


# ---- 결론 검사 (방식 모두 같음) ----
def check_conclusion(it, args, seen, searches=None):
    """모델 결론 → (결론, None) 또는 (None, 돌려보내는 이유). seen: {(회의, 줄): 글} 모델에게 실제로 보인 발언.
    searches: 에이전트가 찾아본 말 (None 이면 찾은 횟수를 보지 않는다)"""
    st = str(args.get("status") or "").strip()
    if st not in MODEL_STATUSES:
        return None, f"status 는 {', '.join(MODEL_STATUSES)} 중 하나여야 해요"
    ev = []
    for e in args.get("evidence") or []:
        try:
            pair = (int(e[0]), int(e[1]))
        except (TypeError, ValueError, IndexError, KeyError):
            return None, "evidence 는 [[회의 번호, 줄 번호], …] 꼴이어야 해요"
        if pair not in ev:
            ev.append(pair)
    if st == SILENT:
        if searches is not None and len(searches) < MIN_SEARCHES:
            return None, f"말 없음은 서로 다른 말로 {MIN_SEARCHES}번 이상 찾아본 뒤에만 낼 수 있어요. 다른 말로 찾아보세요"
        ev = []
    else:
        unseen = [e for e in ev if e not in seen]
        if unseen:
            return None, f"보지 않은 줄을 근거로 썼어요: {[list(e) for e in unseen]}. 먼저 읽으세요"
        ev = [e for e in ev if e[0] > it.meeting]
        if not ev:
            return None, f"{st} 이라고 하려면 {it.meeting}번 회의보다 뒤 회의의 발언 줄이 근거로 있어야 해요"
    said = " ".join(seen[e] for e in ev)
    reason, agenda = str(args.get("reason") or "").strip()[:200], str(args.get("agenda") or "").strip()[:40]
    known = " ".join([it.text, it.owner or "", _day(it.due), said, " ".join(f"{e[0]}번 {e[1]}줄" for e in ev)])
    notes = []
    if (_SURE.search(reason) and not _SURE.search(said)) or unsupported_tokens(reason, known)[1]:
        notes.append("이유에 근거 줄에 없는 숫자나 확정 표현이 있어 뺌")
        reason = ""
    if unsupported_tokens(agenda, known)[1] or _SURE.search(agenda):
        notes.append("안건 이름에 근거에 없는 숫자가 있어 뺌")
        agenda = ""
    return {"status": st, "evidence": [{"meeting": m, "seq": s, "text": seen[(m, s)]} for m, s in ev], "reason": reason,
            "agenda": "" if st in CLOSED else agenda, **({"notes": notes} if notes else {})}, None


def _unsure(why):
    return {"status": CHECK, "evidence": [], "reason": why, "agenda": ""}


class Prep:
    """log(도구 이름, 입력, 결과, 오류): 서버가 실행 기록에 남기는 함수. 없으면 결과의 steps 에만 남는다."""

    def __init__(self, llm, hist, mode="fixed", timeout_s=40.0, log=None, workers=4):
        assert mode in ("agent", "fixed", "links", "all")
        self.llm, self.hist, self.mode, self.timeout_s, self.log = llm, hist, mode, timeout_s, log
        self.workers = workers                           # 항목을 몇 개씩 같이 조사하나 (항목끼리는 서로 보지 않는다)
        self.llm_calls, self.steps = 0, []

    def _ask(self, system, user):
        """모델에 묻는다. 실패하면 한 번 더, 그래도 실패하면 None. 총 호출 상한 같은 우리 쪽 중단(RuntimeError)은 그대로 올린다."""
        for _ in range(2):
            self.llm_calls += 1
            try:
                return self.llm.generate(system, user, self.timeout_s).text
            except RuntimeError:
                raise
            except Exception:
                continue
        return None

    def run(self, items):
        """[{item 정보, status, evidence, reason, agenda, calls, steps}] items 순서 그대로"""
        look = [it for it in items if it.meeting < self.hist.last]
        found = self._all(look) if self.mode == "all" and look else {}
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            out = list(pool.map(lambda it: copy.copy(self)._one(it, found), items))    # 항목마다 사본: steps·호출 수가 섞이지 않게
        self.llm_calls += sum(r["calls"] for r in out)
        return out

    def _one(self, it, found):
        self.llm_calls, self.steps = 0, []
        if it.meeting >= self.hist.last:                 # 확인할 뒤 회의가 아직 없다
            res = {"status": FIRST, "evidence": [], "reason": "가장 최근 회의에서 나왔어요", "agenda": ""}
        elif self.mode == "all":
            res = found.get(it.key) or _unsure("모델이 이 항목을 빠뜨렸어요")
        else:
            res = getattr(self, "_" + self.mode)(it)
        return {"key": it.key, "kind": it.kind, "text": it.text, "meeting": it.meeting, "owner": it.owner,
                "due": it.due.isoformat() if it.due else None, **res, "calls": self.llm_calls, "steps": self.steps}

    def _step(self, it, tool, inp, res=None, error=None):
        self.steps.append({"tool": tool, "input": inp, "result": res, **({"error": error} if error else {})})
        if self.log:
            self.log(tool, {"item": it.text[:80], **inp}, res, error)

    # ---- 연결만 (모델 없음) ----
    def _links(self, it):
        if not it.hints:
            return {"status": SILENT, "evidence": [], "reason": "", "agenda": ""}
        h = it.hints[-1]
        return {"status": FROM_LINK[h["status"]], "evidence": [{k: h[k] for k in ("meeting", "seq", "text")}], "reason": "", "agenda": ""}

    # ---- 고정 순서 ----
    def _fixed(self, it):
        seen, blocks, query, searched = {}, [], it.text.split(" — ", 1)[0], True
        try:
            hits = self.hist.search(query, it.meeting)
            self._step(it, "search_meetings", {"query": query}, {"count": len(hits)})
        except Exception as e:
            hits, searched = [], False
            self._step(it, "search_meetings", {"query": query}, error=type(e).__name__)
        self._see(seen, it, hits)
        for n in sorted({h["meeting"] for h in it.hints}):           # 단서 줄마다 앞뒤 두 줄
            want = {s for h in it.hints if h["meeting"] == n for s in range(h["seq"] - 2, h["seq"] + 3)}
            lines = [x for x in self.hist.read(n, min(want), max(want)) if x["seq"] in want]
            seen.update({(n, x["seq"]): x["text"] for x in lines})
            blocks.append(f"{n}번 회의\n" + "\n".join(f"{x['seq']}. {x['text']}" for x in lines))
        user = brief(self.hist, it) + "\n\n[단서 앞뒤 줄]\n" + ("\n".join(blocks) or "- 없음") + "\n\n[찾은 기록]\n" + _hits_text(hits)
        raw = self._ask(FIXED_SYSTEM, user)
        if raw is None:
            return _unsure("모델이 답하지 못했어요")
        args = _parse(raw)
        if not isinstance(args, dict):
            return _unsure("모델 답을 읽지 못했어요")
        res, why = check_conclusion(it, args, seen)
        if res and res["status"] == SILENT and not searched:     # 찾지 못한 것과 찾기가 실패한 것은 다르다
            res, why = None, "찾기가 실패해 말 없음이라고 할 수 없어요"
        self._step(it, "conclude", {k: args.get(k) for k in ("status", "evidence")}, {"ok": res is not None}, why)
        return res or _unsure("근거를 확인하지 못했어요")

    @staticmethod
    def _see(seen, it, hits):
        """검색 결과 중 발언 한 줄짜리만 '본 줄'로 친다 (회의록 줄·주제 요약은 발언이 아니다)"""
        seen.update({(h["meeting"], h["seq"]): h["text"] for h in it.hints})
        seen.update({(h["meeting"], h["seqs"][0]): h["text"] for h in hits if h["kind"] == "talk" and len(h["seqs"]) == 1})

    # ---- 에이전트 ----
    def _agent(self, it):
        seen, searches, asked = {}, [], set()
        self._see(seen, it, [])
        convo = [brief(self.hist, it)]
        for turn in range(MAX_TURNS):
            if turn == MAX_TURNS - 1:
                convo.append("[시스템] 마지막 차례예요. 지금 conclude 로 끝내세요.")
            raw = self._ask(AGENT_SYSTEM, "\n\n".join(convo))
            if raw is None:
                return _unsure("모델이 답하지 못했어요")
            act = _parse(raw)
            if not isinstance(act, dict) or not isinstance(act.get("args") or {}, dict):
                convo.append("[시스템] JSON 객체 하나로만 답하세요.")
                continue
            tool, args = act.get("tool"), act.get("args") or {}
            if tool == "conclude":
                res, why = check_conclusion(it, args, seen, searches)
                self._step(it, "conclude", {k: args.get(k) for k in ("status", "evidence")}, {"ok": res is not None}, why)
                if res:
                    return res
                convo.append(f"[내 결론] {json.dumps(args, ensure_ascii=False)[:300]}\n[시스템] 결론을 받지 않았어요: {why}")
                continue
            same = json.dumps([tool, args], ensure_ascii=False, sort_keys=True)
            if same in asked:
                convo.append(f"[도구 {tool}] 이미 똑같이 했어요. 다른 것을 해 보거나 conclude 하세요.")
                continue
            asked.add(same)
            convo.append(f"[도구 {tool} {json.dumps(args, ensure_ascii=False)[:200]}]\n{self._tool(it, tool, args, seen, searches)}")
        return _unsure("정한 횟수 안에 알아내지 못했어요")

    def _tool(self, it, tool, args, seen, searches):
        try:
            if tool == "search_meetings":
                q = str(args.get("query") or "").strip()[:100]
                if not q:
                    return "query 가 비어 있어요"
                hits = self.hist.search(q, it.meeting)
                if q not in searches:
                    searches.append(q)
                self._see(seen, it, hits)
                self._step(it, tool, {"query": q}, {"count": len(hits)})
                return _hits_text(hits)
            if tool == "read_lines":
                n, lo, hi = int(args.get("meeting")), int(args.get("from")), int(args.get("to"))
                lo, hi = max(1, min(lo, hi)), max(lo, hi)
                lines = self.hist.read(n, lo, min(hi, lo + MAX_READ - 1))
                seen.update({(n, x["seq"]): x["text"] for x in lines})
                self._step(it, tool, {"meeting": n, "from": lo, "to": hi}, {"count": len(lines)})
                return "\n".join(f"{x['seq']}. {x['text']}" for x in lines) or "그런 줄이 없어요"
            if tool == "get_minutes":
                n = int(args.get("meeting"))
                text = self.hist.minutes(n)
                self._step(it, tool, {"meeting": n}, {"chars": len(text)})
                return text[:2000] or "회의록이 없어요"
        except (TypeError, ValueError):
            return "인자가 잘못됐어요"
        except RuntimeError:
            raise
        except Exception as e:
            self._step(it, tool, {}, error=type(e).__name__)
            return "도구가 실패했어요. 다른 방법으로 알아보세요"
        return f"쓸 수 없는 도구예요: {tool}"

    # ---- 한 번에 전부 (비교용) ----
    def _all(self, items):
        ids, seen, blocks = {f"i{i}": it for i, it in enumerate(items, 1)}, {}, []
        for m in self.hist.meetings[min(it.meeting for it in items):]:
            lines = self.hist.read(m["n"], 1, 10 ** 6)
            seen.update({(m["n"], x["seq"]): x["text"] for x in lines})
            blocks.append(f"{m['n']}번 회의 {m['date']}\n" + "\n".join(f"{x['seq']}. {x['text']}" for x in lines))
        user = "[항목]\n" + "\n".join(f"{i}. {describe(it)}" for i, it in ids.items()) + "\n\n[발언]\n" + "\n\n".join(blocks)
        data = _parse(self._ask(ALL_SYSTEM, user) or "")
        out = {}
        for a in (data or {}).get("items") or []:
            it = ids.get(str(a.get("id"))) if isinstance(a, dict) else None
            if it:
                res, why = check_conclusion(it, a, seen)
                out[it.key] = res or _unsure(why)
        return out


# ---- 고르기와 안건 순서 (코드) ----
def pick(items, limit=MAX_ITEMS):
    """조사할 항목을 최근 회의 것부터 limit 개. (고른 것(원래 순서), 남긴 수)"""
    if len(items) <= limit:
        return list(items), 0
    keep = {it.key for it in sorted(items, key=lambda it: -it.meeting)[:limit]}
    return [it for it in items if it.key in keep], len(items) - limit


def agenda(results, today):
    """안건에 넣을 만한 것. 담당 없음·기한 지남 → 미룬 주제 → 이어지는 일. 끝남·바뀜은 뺀다."""
    out = []
    for i, r in enumerate(results):
        if r["status"] in CLOSED:
            continue
        tags = []
        if r["kind"] == "todo":
            if not r["owner"]:
                tags.append("담당 없음")
            if r["due"] and r["due"] < today.isoformat():
                tags.append("기한 지남")
        rank = 0 if tags else 1 if r["kind"] == "topic" else 2
        name = r["text"].split(" — ", 1)[0]
        title = r["agenda"] or (f"{name} 정하기" if r["kind"] == "topic" else f"{name} 어떻게 됐는지")
        out.append((rank, -r["meeting"], i, {"key": r["key"], "title": title, "tags": tags}))
    return [x[3] for x in sorted(out, key=lambda x: x[:3])]
