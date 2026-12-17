"""회의 도우미 ① — 회의 중에 '알릴지·미룰지·가만있을지'를 판단한다.

두 방식을 같은 입력·같은 기록 형식으로 만들어 비교한다 (docs/EVAL_CRITERIA.md 2-1).
  agent  모델이 도구를 골라 쓰고 스스로 멈춘다 (후보당 최대 6번)
  fixed  순서가 고정이다: 근거 줄 읽기 → (결정이면) 지난 회의록 검색 → 모델 1번 호출 → 코드가 알림/보류 실행

모델 연결은 팀의 shared.llm 과 같은 generate(system, user, timeout_s) 하나만 쓴다.
도구 호출은 JSON 한 개를 돌려주는 방식이라 공급자가 바뀌어도 그대로 돈다.
"""
import json
import re
from dataclasses import dataclass, field

from .tools import reply_owner, AGENT1_TOOLS, Toolbox

SYSTEM = """너는 회의 중에 조용히 옆에서 보는 도우미야. 사람 대신 결정하거나 확정하지 않아. 알릴지, 미룰지, 가만있을지만 판단해.

[할 일의 종류]
- missing_owner_or_due: 할 일인데 담당이나 기한이 발언에 없을 때 알려
- conflict: 이번 결정이 지난 회의록과 달라 보일 때 ("달라 보여요" 라고 써, 근거 줄 필수)
- carry_over: 지난 회의에서 이어진 일이 아직 안 끝난 것으로 보일 때
- weak_evidence: 결정처럼 보이는데 동의·확정 발언이 약할 때

[규칙]
- 담당·기한은 절대 네가 채우지 마. 비어 있다고만 알려.
- "확정", "결정됐어요", "공유했어요" 같은 말은 쓰지 마. "~로 보여요", "~라는 말이 나왔어요"로 써.
- 알림에는 근거 줄 번호가 꼭 있어야 해. 번호는 도구로 읽은 줄만 써.
- 담당이나 기한이 뒤에 나올 수 있는 상황이면 바로 알리지 말고 schedule_recheck 로 미뤄 (after_seq = 지금 줄 번호 + 3 ~ 8).
- 할 일이 아닌 것(일정 합의, 회의 정리 공유, 약한 언급)은 알리지 마. 가만있는 게 맞아.
- 같은 항목은 한 번만 알려.
- "~해볼까요", "~할 수도 있어요", "확인해 보자", "가능하면"처럼 가능성만 말한 약한 언급은 할 일이 아니야. 안 함.
- 할 일인데 "담당은 다음에 정하자"처럼 담당이 비어 있다고 서로 확인한 말이 나왔으면 보류하지 말고 바로 알려.
- 정하지 않고 "알아보고 다음에 다시 얘기하자"처럼 주제를 미룬 것은 할 일이 아니야. 안 함.
- "계속 신경 쓰겠습니다", "꾸준히 살피겠습니다"처럼 구체적인 일 없이 다짐만 한 말은 할 일이 아니야. 안 함.
- 후보가 사실 결정 내용을 되풀이한 것("~로 정하기", "~를 포함하기", "~를 먼저 만들기")이면 할 일이 아니야. 안 함으로 끝내.
{final_note}
[도구] (한 번에 하나만)
{tools}

[답하는 방식] 매번 JSON 객체 하나만 써. 설명 글 없이.
도구를 쓸 때: {{"tool": "도구이름", "args": {{...}}}}
끝낼 때:     {{"final": {{"decision": "알림" | "보류" | "안 함", "reason": "한 줄 이유"}}}}
- "알림"으로 끝내려면 emit_alert 가 성공해 있어야 하고, "보류"로 끝내려면 schedule_recheck 가 성공해 있어야 해."""

TOOL_HELP = {
    "get_board": "get_board(agenda_id?) 지금 보드의 결정·할 일",
    "get_utterances": "get_utterances(seqs=[..]) 또는 get_utterances(after_seq=N, limit=30) 줄 읽기",
    "search_past_minutes": "search_past_minutes(query, k=5) 지난 회의록 검색",
    "get_open_items": "get_open_items() 담당·기한이 빈 할 일 목록",
    "get_recent_alerts": "get_recent_alerts(n=10) 이미 낸 알림과 예약된 다시 보기",
    "emit_alert": "emit_alert(kind, text, evidence_seqs, reason, item_id, missing, past_ref) 알림 내기. missing_owner_or_due 는 missing=[\"owner\"] / [\"due\"] / [\"owner\",\"due\"] 로 무엇이 비었는지 꼭 적어. 근거 줄에 이미 담당·기한이 있으면 코드가 막아",
    "schedule_recheck": "schedule_recheck(item_id, after_seq, reason) 나중에 다시 보기",
}

FIXED_SYSTEM = """너는 회의 중에 조용히 옆에서 보는 도우미야. 아래 후보 하나에 대해 알릴지 판단해. 담당·기한은 절대 채우지 마. "확정/결정됐어요" 같은 말은 쓰지 마.
답은 JSON 하나: {{"decision": "알림" | "보류" | "안 함", "kind": "missing_owner_or_due|conflict|carry_over|weak_evidence", "text": "알림 문장(알림일 때만)", "evidence_seqs": [줄 번호], "reason": "한 줄 이유", "missing": ["owner" 또는 "due" 또는 둘 다](missing_owner_or_due 일 때, 근거 줄에 이미 담당·기한이 있으면 코드가 막아), "past_ref": "견준 지난 회의록 줄(conflict 일 때만, [지난 회의록 검색]의 text 를 그대로)", "recheck_after_seq": 숫자(보류일 때만)}}
- 할 일인데 담당·기한이 비었고 뒤에 나올 것 같지 않으면 알림, 뒤에 나올 수 있으면 보류
- 일정 합의, 회의 정리 공유, 약한 언급은 안 함
- 지난 회의록과 달라 보이면 conflict ("달라 보여요" 로 쓰고 근거 줄 필수, 견준 지난 회의록 줄을 past_ref 에 그대로. 없으면 코드가 막아)
- 할 일인데 "담당은 다음에 정하자"처럼 담당이 비어 있다고 서로 확인한 말이 나왔으면 보류하지 말고 알림
- 정하지 않고 "알아보고 다음에 다시 얘기하자"처럼 주제를 미룬 것은 할 일이 아니니 안 함
- "계속 신경 쓰겠습니다", "꾸준히 살피겠습니다"처럼 구체적인 일 없이 다짐만 한 말은 할 일이 아니니 안 함
- 후보가 사실 결정 내용을 되풀이한 것("~로 정하기", "~를 포함하기")이면 할 일이 아니니 안 함
- "~해볼까요", "~할 수도 있어요", "확인해 보자"처럼 가능성만 말한 약한 언급은 할 일이 아니니 안 함
{final_note}"""


@dataclass
class Candidate:
    key: str            # 보드를 다시 만들어도 같게 유지되는 이름 (할 일 번호는 매번 바뀐다)
    type: str           # todo | decision | recheck
    item_id: str
    text: str
    evidence: list
    missing: list = field(default_factory=list)


def candidates(board, rechecks, handled, has_search=True):
    """이번 보드에서 판단할 후보. 이미 끝낸 것(알림·가만있음)과 아직 시간이 안 된 보류는 뺀다."""
    now = board.get("basedOnSeq") or 0
    out, seen = [], set()
    for a in board.get("agendas", []):
        for t in a.get("todos", []):
            miss = [n for n, v in (("owner", t["assigneeName"]), ("due", t["dueText"])) if not v]
            ev = t["evidenceSeqs"]
            key = f"todo@{min(ev)}" if ev else f"todo:{t['task']}"
            if not miss or key in handled or key in seen:
                continue
            if any(r["itemId"] == key and r["afterSeq"] > now for r in rechecks):
                continue                                            # 보류 중, 아직 때가 아님
            seen.add(key)
            out.append(Candidate(key, "todo", key, t["task"], ev, miss))
        for d in a.get("decisionPoints", []):
            key = f"dp@{d['decisionPointId']}"
            if has_search and d["status"] == "DECIDED" and key not in handled and key not in seen:
                seen.add(key)
                out.append(Candidate(key, "decision", key, d["decisionText"], d["evidenceSeqs"]))
    return out


def _brief(c, now):
    miss = f" / 비어 있음: {', '.join(c.missing)}" if c.missing else ""
    return f"지금까지 들어온 줄: {now}번\n후보({c.type}) 번호 {c.item_id}: {c.text}\n근거 줄: {c.evidence}{miss}"


def _parse(text):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


class Agent1:
    MAX_EVALS = 3          # 한 후보를 다시 보는 횟수 상한. 마지막 번째는 보류할 수 없다

    def __init__(self, llm, tb: Toolbox, mode="agent", timeout_s=40.0):
        assert mode in ("agent", "fixed")
        self.llm, self.tb, self.mode, self.timeout_s = llm, tb, mode, timeout_s
        self.handled, self.log, self.llm_calls = set(), [], 0
        self.evals, self.held = {}, set()
        self.model_errors = 0                      # 모델 호출이 끝내 실패한 횟수 (방식 비교에 섞이지 않게 따로 센다)
        self.last_raw = None                       # 마지막 모델 답 원문. 판단 기록에 같이 남겨 "안 함"의 이유를 나중에 가릴 수 있게 한다 (S5 12-09)

    def step(self, board):
        """보드 한 장이 새로 올 때마다 부른다. 이 안에서 후보마다 판단한다."""
        now = board.get("basedOnSeq") or 0
        self.tb.board, self.tb.now_seq = board, now
        due = [r for r in self.tb.rechecks if r["afterSeq"] <= now and r["itemId"] not in self.handled]
        self.tb.rechecks = [r for r in self.tb.rechecks if r not in due]      # 때가 된 보류는 꺼내서 다시 판단한다
        self._judge(candidates(board, self.tb.rechecks, self.handled, has_search=self.tb.search_fn is not None),
                    now, due, final=False)

    def finish(self, board):
        """회의가 끝났을 때 한 번 부른다. 아직 보류 중인 후보는 알림 또는 안 함으로 마무리한다 (이제 더 들을 말이 없다)."""
        now = max((u["seq"] for u in self.tb.utterances), default=board.get("basedOnSeq") or 0)
        self.tb.board, self.tb.now_seq = board, now
        self.tb.rechecks = []
        left = [c for c in candidates(board, [], self.handled, has_search=self.tb.search_fn is not None) if c.key in self.held]
        self._judge(left, now, [], final=True)

    def finish_late(self, board):
        """회의를 마무리한 뒤 팀의 마지막 보드가 늦게 왔을 때 한 번 부른다 (docs/LATE_TEAM_FINISH.md).
        그 보드에서 아직 판단하지 않은 후보만 마무리 판단(보류 없음)으로 본다. 이미 판단한 후보는 다시 보지 않는다."""
        now = max((u["seq"] for u in self.tb.utterances), default=board.get("basedOnSeq") or 0)
        self.tb.board, self.tb.now_seq = board, now
        self.tb.rechecks = []
        self._judge(candidates(board, [], self.handled, has_search=self.tb.search_fn is not None), now, [], final=True)

    def _ask(self, system, user):
        """모델에 묻는다. 실패하면 한 번 더 묻고, 그래도 실패하면 None (그 후보는 '안 함'으로 기록된다)."""
        for attempt in range(2):
            self.llm_calls += 1
            try:
                self.last_raw = self.llm.generate(system, user, self.timeout_s).text
                return self.last_raw
            except RuntimeError:
                raise                              # 총 호출 상한 같은 우리 쪽 중단은 그대로 멈춘다
            except Exception as e:                 # 공급자 오류(빈 응답, 시간 초과 등)
                self.last_error = type(e).__name__ + ": " + str(e)[:60]
        self.model_errors += 1
        return None

    def _judge(self, cands, now, due, final):
        for c in cands:
            self.tb.scope = c.key
            self.tb.calls[c.key] = 0                                # 깨어날 때마다 새로 센다
            self.evals[c.key] = self.evals.get(c.key, 0) + 1
            no_hold = final or self.evals[c.key] >= self.MAX_EVALS
            self.last_raw = None
            res = self._agent(c, now, no_hold) if self.mode == "agent" else self._fixed(c, now, no_hold)
            res.update(key=c.key, atSeq=now, recheckDue=any(r["itemId"] == c.key for r in due), final=final,
                       toolCalls=self.tb.calls.get(c.key, 0), raw=self.last_raw)
            self.log.append(res)
            if res["decision"] in ("알림", "안 함"):
                self.handled.add(c.key); self.held.discard(c.key)
            else:
                self.held.add(c.key)
            # 보류는 rechecks 에 남아 있다가 때가 되면 위에서 꺼내져 다시 후보가 된다

    # ---- 에이전트 방식 ----
    def _agent(self, c, now, no_hold=False):
        tools = [t for t in AGENT1_TOOLS if not (no_hold and t == "schedule_recheck")]
        note = "- 지금은 보류할 수 없어. 알림 또는 안 함으로 끝내." if no_hold else ""
        system = SYSTEM.format(tools="\n".join(f"- {TOOL_HELP[t]}" for t in tools), final_note=note)
        convo = [_brief(c, now)]
        n_alert, n_rech = len(self.tb.alerts), len(self.tb.rechecks)
        for _ in range(self.tb.caps.agent1_per_candidate + 1):
            raw = self._ask(system, "\n\n".join(convo))
            if raw is None:
                return {"decision": "안 함", "reason": f"모델 오류로 판단하지 못함 ({self.last_error})", "modelError": True}
            act = _parse(raw)
            if not act:
                convo.append("[시스템] JSON 하나로만 답해줘.")
                continue
            if "final" in act:
                f = act["final"] or {}
                d = f.get("decision", "안 함")
                if d == "알림" and len(self.tb.alerts) == n_alert:
                    return {"decision": "안 함", "reason": "알림으로 끝냈지만 emit_alert 가 성공하지 않음 → 알리지 않음"}
                if d == "보류" and len(self.tb.rechecks) == n_rech:
                    # 모델은 보류하려 했지만 예약을 안 걸었다 → 코드가 기본 예약(5줄 뒤)을 대신 건다. 후보를 닫아 버리지 않는다
                    r = self.tb.call("schedule_recheck", item_id=c.key, after_seq=now + 5, reason=f.get("reason") or "보류")
                    if not r.get("ok") and "이미" not in r.get("error", ""):
                        return {"decision": "안 함", "reason": f"보류 예약이 막힘: {r.get('error')}"}
                    return {"decision": "보류", "reason": (f.get("reason") or "") + " (예약은 코드가 기본값으로 걸었음)"}
                return {"decision": d if d in ("알림", "보류", "안 함") else "안 함", "reason": f.get("reason", "")}
            tool = act.get("tool")
            if tool not in tools:
                convo.append(f"[시스템] 쓸 수 없는 도구예요: {tool}")
                continue
            r = self.tb.call(tool, **(act.get("args") or {}))
            convo.append(f"[도구 {tool} 결과] {json.dumps(r, ensure_ascii=False)[:1800]}")
            if not r.get("ok") and "한도" in r.get("error", ""):
                convo.append("[시스템] 호출 한도예요. 지금 final 로 끝내세요.")
        return {"decision": "안 함", "reason": "한도 안에서 끝내지 못함 → 알리지 않음"}

    # ---- 고정 순서 방식 ----
    def _fixed(self, c, now, no_hold=False):
        tb = self.tb
        lo = min(c.evidence) if c.evidence else now
        lines = tb.call("get_utterances", seqs=[s for s in range(lo, min(now, max(c.evidence or [now]) + 3) + 1)])
        past = tb.call("search_past_minutes", query=c.text, k=3) if c.type == "decision" else {"hits": []}
        user = (_brief(c, now) + f"\n\n[근거 줄과 뒤 3줄]\n{json.dumps(lines.get('lines', []), ensure_ascii=False)}"
                + f"\n\n[지난 회의록 검색]\n{json.dumps(past.get('hits', []), ensure_ascii=False)[:1500]}")
        system = FIXED_SYSTEM.format(final_note="- 지금은 보류할 수 없어. 알림 또는 안 함으로 답해." if no_hold else "")
        raw = self._ask(system, user)
        if raw is None:
            return {"decision": "안 함", "reason": f"모델 오류로 판단하지 못함 ({self.last_error})", "modelError": True}
        v = _parse(raw)
        if v is None:                              # JSON 으로 읽지 못함. 예전에는 이유 없이 "안 함"이 됐다 (S5 12-09)
            return {"decision": "안 함", "reason": "모델 답을 JSON 으로 읽지 못함 → 알리지 않음", "parseError": True}
        d = v.get("decision", "안 함")
        if no_hold and d == "보류":
            d, v["reason"] = "안 함", "보류할 수 없는 때인데 보류로 답함 → 알리지 않음"
        if d == "알림":
            r = tb.call("emit_alert", kind=v.get("kind", "missing_owner_or_due"), text=v.get("text", ""),
                        evidence_seqs=v.get("evidence_seqs") or c.evidence, reason=v.get("reason", ""), item_id=c.key, missing=v.get("missing") or c.missing,
                        past_ref=v.get("past_ref"))   # 예전에는 넘기지 않아 고정 방식의 충돌 알림이 늘 막혔다 (S5 다시 실행 12-09)
            if not r.get("ok"):
                return {"decision": "안 함", "reason": f"알림이 막힘: {r.get('error')}"}
        elif d == "보류":
            r = tb.call("schedule_recheck", item_id=c.key, after_seq=int(v.get("recheck_after_seq") or now + 5), reason=v.get("reason", "보류"))
            if not r.get("ok"):
                return {"decision": "안 함", "reason": f"보류가 막힘: {r.get('error')}"}
        else:
            d = "안 함"
        return {"decision": d, "reason": v.get("reason", "")}


# ---------------------------------------------------------------------------------------------
# 새 발언 읽기: 보드에 없는 것(아직 결정 안 된 제안, 놓친 할 일)을 잡는다.
SCAN_SYSTEM = """너는 회의 중에 조용히 옆에서 보는 도우미야. 방금 들어온 발언(창)을 읽고 알릴 게 있는지만 판단해. 결정하거나 확정하지 않아.

찾는 것 두 가지
1. conflict: 누가 말한 값(숫자·날짜·선택)이 지난 회의에서 정한 것과 다르게 나왔을 때. 반드시 search_past_minutes 로 지난 회의록을 찾아서, 찾은 줄을 past_ref 에 그대로 적어. 찾지 않고는 알리지 마.
   발언 직후 다른 사람이 "지난번에 정했던 것"을 상기시키며 바로잡아도, 충돌이 나온 사실은 알려도 돼 (글에 "달라 보여요" 를 써).
2. missing_owner_or_due: 누가 하겠다/해야 한다고 한 구체적인 일인데, 아래 '보드'에 없고 담당이나 기한이 발언에 없을 때.
이미 보드에 있는 일(근거 줄이 겹침)은 건드리지 마. 약한 언급("~해볼까요", "~할 수도")과 일정 합의, 회의 정리 공유는 알리지 마.
정하지 않고 "다음에 다시 얘기하자"고 미룬 주제, 구체적인 일 없이 "계속 신경 쓰겠다"는 다짐도 할 일이 아니니 알리지 마. 할 일인데 담당만 "다음에 정하자"고 미룬 것은 알려.
값이 같은 방향("이메일 로그인은 나중에 검토")이면 충돌이 아니야.
담당·기한은 절대 네가 채우지 마. "확정/결정됐어요" 도 쓰지 마. item_id 는 "scan@<첫 줄 번호>" 로 써.
search_past_minutes 는 한 창에서 최대 2번만 써. 충돌이 맞다 싶으면 바로 emit_alert 로 알려.
지난 회의에서 이어진 일을 "끝났다/했다/올렸다"고 보고하는 말은 새 할 일이 아니야. 알리지 마.

[도구] (한 번에 하나만)
{tools}

[답하는 방식] JSON 객체 하나만. 도구: {{"tool": "이름", "args": {{...}}}} / 끝: {{"final": {{"decision": "알림" | "안 함", "reason": "한 줄"}}}}
알림으로 끝내려면 emit_alert 가 성공해 있어야 해."""

SCAN_MAX_CALLS = 8      # 새 발언 읽기 창 하나의 도구 호출 상한 (후보 판단은 6번)
SCAN_TOOLS = ["get_board", "get_utterances", "search_past_minutes", "get_recent_alerts", "emit_alert"]

SCAN_PICK = """아래 새 발언(창)에서 두 종류의 줄을 골라. 설명 없이 JSON 하나.
{"claims": [{"seq": 줄번호, "kind": "value" | "task", "query": "지난 회의록에서 찾을 말(value 일 때)"}]}
- value: 숫자·날짜·선택처럼 지난 회의에서 정했을 수 있는 값을 새로 말한 줄
- task: 누가 하겠다/해야 한다고 한 구체적인 일 (보드에 이미 있는 일, 약한 언급, 일정 합의, 정리 공유는 뺀다. 지난 회의에서 이어진 일을 "끝났다/했다/올렸다"고 보고하는 말도 뺀다. 정하지 않고 "다음에 다시 얘기하자"고 미룬 주제, 구체적인 일 없이 "계속 신경 쓰겠다"는 다짐도 뺀다)
없으면 {"claims": []}"""

SCAN_JUDGE = """새 발언(창), 보드, 지난 회의록 검색 결과를 보고 알릴 것만 골라. 설명 없이 JSON 하나.
{"alerts": [{"kind": "conflict" | "missing_owner_or_due", "text": "알림 문장", "evidence_seqs": [줄 번호], "past_ref": "지난 회의록 줄(충돌일 때, 검색 결과 글 그대로)", "reason": "한 줄", "item_id": "scan@첫 줄 번호", "missing": ["owner" 또는 "due" 또는 둘 다](missing_owner_or_due 일 때)}]}
- conflict: 말한 값이 지난 회의록과 다를 때만. 글에 "달라 보여요" 를 쓰고 past_ref 필수
- missing_owner_or_due: 할 일인데 담당·기한이 발언에 없고 보드에 없는 것. 약한 언급, "다음에 다시 얘기하자"고 미룬 주제, "계속 신경 쓰겠다"는 다짐은 제외 (할 일인데 담당만 "다음에 정하자"고 미룬 것은 알림)
- 담당·기한은 네가 채우지 마. "확정/결정됐어요" 금지. 알릴 게 없으면 {"alerts": []}
- 지난 회의에서 이어진 일을 "끝났다/했다/올렸다"고 보고하는 말은 새 할 일이 아니니 알리지 마"""


def _window_text(lines, board_brief):
    body = "\n".join(f"[{u['seq']}] {u['text']}" for u in lines)
    return f"[새 발언]\n{body}\n\n[보드]\n{board_brief}"


def _reply_hint(utterances, lines):
    """창 안 요청 줄에 다른 사람이 '예, 알겠습니다'처럼 답했으면 알려 준다 (창 뒤에 이미 들어온 줄도 본다). 없으면 빈 글이라 입력이 그대로다."""
    out = []
    for u in lines:
        got = reply_owner(utterances, [u["seq"]])
        if got:
            out.append(f"- {u['seq']}줄 요청에 {got[1]}줄 {got[0]}이(가) '{got[2]}'로 답함 → {got[0]}을(를) 담당으로 본다")
    return ("\n\n[답한 사람]\n" + "\n".join(out)) if out else ""


def _board_brief(board):
    out = []
    for a in board.get("agendas", []):
        out += [f"결정 {d['decisionText']} (근거 {d['evidenceSeqs']})" for d in a.get("decisionPoints", [])]
        out += [f"할 일 {t['task']} 담당:{t['assigneeName']} 기한:{t['dueText']} (근거 {t['evidenceSeqs']})" for t in a.get("todos", [])]
    return "\n".join(out) or "(비어 있음)"


def scan(self, lines, board):
    """새 발언 창 하나를 읽는다. 보드가 없는 것(제안, 놓친 할 일)을 잡는 길."""
    tb = self.tb
    end = lines[-1]["seq"]
    tb.board, tb.now_seq = board, end
    key = f"scan@{lines[0]['seq']}"
    tb.scope = key
    tb.calls[key] = 0
    tb.caps.agent1_per_candidate = max(tb.caps.agent1_per_candidate, SCAN_MAX_CALLS)
    hint = _reply_hint(tb.utterances, lines)
    user = _window_text(lines, _board_brief(board)) + hint
    if hint:                                       # 알려 준 답 줄(창 뒤일 수 있음)도 근거로 적을 수 있게 (REPLY_OWNER.md 5절)
        got = [reply_owner(tb.utterances, [u["seq"]]) for u in lines]
        tb.now_seq = max([end] + [g[1] for g in got if g])
    n0 = len(tb.alerts)
    self.last_raw = None
    if self.mode == "agent":
        res = self._scan_agent(user)
    else:
        res = self._scan_fixed(user, lines)
    res.update(key=key, atSeq=end, toolCalls=tb.calls.get(key, 0), alerts=len(tb.alerts) - n0, scan=True, raw=self.last_raw)
    self.log.append(res)


def _scan_agent(self, user):
    tb = self.tb
    system = SCAN_SYSTEM.format(tools="\n".join(f"- {TOOL_HELP[t]}" for t in SCAN_TOOLS))
    convo, n0 = [user], len(tb.alerts)
    for _ in range(SCAN_MAX_CALLS + 1):
        raw = self._ask(system, "\n\n".join(convo))
        if raw is None:
            return {"decision": "안 함", "reason": f"모델 오류 ({self.last_error})", "modelError": True}
        act = _parse(raw)
        if not act:
            convo.append("[시스템] JSON 하나로만 답해줘.")
            continue
        if "final" in act:
            f = act["final"] or {}
            d = "알림" if len(tb.alerts) > n0 else "안 함"
            return {"decision": d, "reason": f.get("reason", "")}
        tool = act.get("tool")
        if tool not in SCAN_TOOLS:
            convo.append(f"[시스템] 쓸 수 없는 도구예요: {tool}")
            continue
        r = tb.call(tool, **(act.get("args") or {}))
        convo.append(f"[도구 {tool} 결과] {json.dumps(r, ensure_ascii=False)[:1800]}")
        if not r.get("ok") and "한도" in r.get("error", ""):
            convo.append("[시스템] 호출 한도예요. 지금 final 로 끝내세요.")
    return {"decision": "안 함", "reason": "한도 안에서 끝내지 못함"}


def _scan_fixed(self, user, lines):
    tb = self.tb
    raw = self._ask(SCAN_PICK, user)
    if raw is None:
        return {"decision": "안 함", "reason": f"모델 오류 ({self.last_error})", "modelError": True}
    claims = (_parse(raw) or {}).get("claims") or []
    if not claims:
        return {"decision": "안 함", "reason": "비교하거나 알릴 줄이 없음"}
    found = []
    for c in claims[:3]:
        if c.get("kind") == "value" and c.get("query"):
            found.append({"seq": c.get("seq"), "kind": "value", "hits": tb.call("search_past_minutes", query=c["query"], k=3).get("hits", [])})
        else:
            found.append({"seq": c.get("seq"), "kind": c.get("kind")})
    raw = self._ask(SCAN_JUDGE, user + "\n\n[지난 회의록 검색]\n" + json.dumps(found, ensure_ascii=False)[:2500])
    if raw is None:
        return {"decision": "안 함", "reason": f"모델 오류 ({self.last_error})", "modelError": True}
    n0, blocked = len(tb.alerts), []
    for a in (_parse(raw) or {}).get("alerts") or []:
        r = tb.call("emit_alert", kind=a.get("kind", ""), text=a.get("text", ""), evidence_seqs=a.get("evidence_seqs") or [],
                    reason=a.get("reason", ""), item_id=a.get("item_id"), past_ref=a.get("past_ref"), missing=a.get("missing"))
        if not r.get("ok"):
            blocked.append(r.get("error"))
    return {"decision": "알림" if len(tb.alerts) > n0 else "안 함",
            "reason": "; ".join(blocked)[:200] if blocked else "판정 완료"}


Agent1.scan, Agent1._scan_agent, Agent1._scan_fixed = scan, _scan_agent, _scan_fixed
