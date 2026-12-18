"""에이전트가 쓰는 도구 9개 (회의 도우미 ①, 마무리 검토 ②).

원칙
  - 도구는 읽기와 기록만 한다. 결정을 확정하거나 공유하거나 빈칸을 채우는 도구는 없다.
  - 모든 도구는 검증에서 막히면 예외 대신 {"ok": False, "error": "..."} 를 돌려준다 (에이전트가 고쳐 다시 부르게).
  - 호출 상한을 넘으면 {"ok": False, "error": "호출 한도"} (통제는 코드가 한다).
  - 이 파일은 LLM을 부르지 않는다. 에이전트 루프는 따로 둔다.
"""
import re
from dataclasses import dataclass, field

ALERT_KINDS = {"missing_owner_or_due", "conflict", "carry_over", "weak_evidence"}
FORBIDDEN_IN_ALERT = re.compile(r"확정|결정(됐|되었|했)|공유했|공유합니다|담당은 .{1,6}(입니다|예요)")
CONFLICT_PHRASE = "달라 보여요"


DUE_WORDS = re.compile(r"다음 ?주|이번 ?주|내일|오늘|모레|[월화수목금토일]요일|[0-9]+월|[0-9]+일|까지|다음 회의|주말")
# 기한을 묻는 말의 '까지'("언제까지 될까요?")는 기한이 아직 없다는 뜻이라 기한 표현에서 뺀다 (wherewe/docs/DUE_QUESTION.md).
# 수량·시간 범위의 '까지'("24팀까지", "5시까지")는 그대로 둔다.
DUE_QUESTION = re.compile(r"(언제|며칠|몇 ?[시일주])\s*까지")
# "지금까지·현재까지"의 '까지'는 지금 이때까지라는 뜻이지 기한이 아니다 (실제 회의 기록에서 찾음, DUE_QUESTION.md 2절). "오늘까지"는 기한이라 넣지 않는다
DUE_SINCE = re.compile(r"(지금|현재|여태|아직|이제|그동안)\s*까지")
# 기한 낱말 뒤의 '부터'는 시작이지 마감이 아니다 ("금요일부터 받아야 해요", 시리즈 G 에서 찾음, docs/ALERT_GUARD_SPEAKER.md)
GUARD_SPEECH_ONLY = True     # 평가 재생에서 고치기 전과 견줄 때만 False (eval/alert_guard_check.py)
DUE_START = re.compile(r"(다음 ?주|이번 ?주|내일|오늘|모레|[월화수목금토일]요일|[0-9]+월(?: ?[0-9]+일)?|[0-9]+일|주말)\s*부터")

SELF_WORDS = re.compile(r"제가|저는|저도|제 쪽|내가")
# 요청에 다른 사람이 받아 답한 꼴 (docs/REPLY_OWNER.md). 실제 질의응답 회의에서 담당이 화자로만 드러난다
REQUEST_WORDS = re.compile(r"주세요|주시고|주시면|주셨으면|주시기|해 ?달라|부탁|맡아|해 주실")
ACCEPT_REPLY = re.compile(r"^(예|네)[,.\s!]*(예[,.\s]*)?.{0,20}(알겠습니다|알겠어요|하겠습니다|할게요|그렇게 하겠|하도록 하겠)")
SPEAKER_PREFIX = re.compile(r"^\s*([^\s:]{1,10}(?: [^\s:]{1,10})?)\s*:\s*")


def speaker_and_text(u):
    """(화자, 말). 화자 칸이 비면 글 앞 "이름: " 에서 읽는다 (화면에서 적은 발언, "가 위원" 처럼 띄어쓰기 하나까지)."""
    text = u.get("text") or ""
    if u.get("speaker"):
        return u["speaker"], text
    m = SPEAKER_PREFIX.match(text)
    return (m.group(1), text[m.end():]) if m else ("", text)


def reply_owner(utterances, seqs):
    """근거 줄 중 요청 말이 있는 줄 뒤 두 줄 안에 다른 화자가 수락 말로 답했으면 (화자, 답한 줄 번호, 답 글). 없으면 None."""
    by = {u["seq"]: u for u in utterances}
    for s in sorted(seqs or []):
        if s not in by:
            continue
        asker, said = speaker_and_text(by[s])
        if not REQUEST_WORDS.search(said):
            continue
        for r in (s + 1, s + 2):
            if r in by:
                who, reply = speaker_and_text(by[r])
                if who and who != asker and ACCEPT_REPLY.search(reply):
                    return who, r, reply.strip()[:30]
    return None
REFER_START = re.compile(r"^(?:[^:\s]{1,10}:\s*)?(그건|그거|그것|그 일)")     # 앞 줄의 일을 가리키며 시작하는 말 (앞에 붙은 "이름: " 은 건너뜀)
# 담당을 아직 안 정했다는 말로 시작하는 줄: 자기 할 일 없이 앞 줄의 할 일을 받는다 (규칙 C, docs/ALERT_OWNER_DEFER_DUP.md. 시리즈 H 창 경계 겹침)
OWNER_DEFER_START = re.compile(r"^(?:[^:\s]{1,10}:\s*)?(?:(?:아직|그럼|일단|근데)\s*)?(맡을 사람|담당자?[은는가]|누가 맡을지|누가 할지)")
OWNER_DEFER_RULE = True     # 평가 재생에서 고치기 전과 견줄 때만 False (eval/owner_defer_dup_check.py)


def due_word(text):
    """근거 글에 기한 표현이 있으면 그 낱말, 없으면 None."""
    t = DUE_SINCE.sub(" ", DUE_QUESTION.sub(" ", text))
    m = DUE_WORDS.search(DUE_START.sub(" ", t) if GUARD_SPEECH_ONLY else t)
    return m.group(0) if m else None


_PARTICLE = set("까로으입이은는을를에와과부도의가라야예께쯤엔")     # 숫자 뒤에 붙는 조사·어미의 첫 글자 (단위 글자 월·일·개·명·원·만·천 등은 넣지 않는다)
_ISO_DATE = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})")


_SHORT_YEAR = re.compile(r"(?<![\d.])(\d{2})년")


def _with_date_forms(blob):
    """근거 글의 2026-11-27 을 '2026년 11월 27일'로도 읽게 덧붙인다 (팀 회의록 조각과 회의 날짜가 이 꼴이다).
    두 자리 연도 '22년'은 '2022년'으로도 읽는다 (실제 회의 발언 꼴, docs/LONG_MEETING_ASK.md)."""
    extra = [f"{y}년 {int(m)}월 {int(d)}일" for y, m, d in _ISO_DATE.findall(blob)]
    extra += [f"20{y}년" for y in _SHORT_YEAR.findall(blob)]
    return blob + (" " + " ".join(extra) if extra else "")


_NATIVE_ONES = {"한": 1, "하나": 1, "두": 2, "둘": 2, "세": 3, "셋": 3, "네": 4, "넷": 4, "다섯": 5,
                "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9}
_NATIVE_TENS = {"열": 10, "스무": 20, "스물": 20, "서른": 30, "마흔": 40, "쉰": 50}
_ONES_ALT = "|".join(sorted(_NATIVE_ONES, key=len, reverse=True))
_TENS_ALT = "|".join(sorted(_NATIVE_TENS, key=len, reverse=True))
# 고유어 수 + (띄어쓰기 0~1칸) + 단위 글자 하나. 앞이 한글이면 낱말 속이라 뺀다 ("주세 요" 같은)
_NATIVE_NUM = re.compile(rf"(?<![가-힣])(?:({_TENS_ALT})({_ONES_ALT})?|({_ONES_ALT}))( ?)([가-힣])")
_ROUGH_NEXT = set("한두세네너")   # "한두 명", "두세 곳", "서너 개" 같은 어림수: 바로 뒤가 또 수 글자면 읽지 않는다


def _with_number_forms(blob):
    """근거 글의 '두 곳'·'서른 명'·'열두 개'를 '2곳'·'30명'·'12개'로도 읽게 덧붙인다 (CITATION_NUMBER_WORDS.md)."""
    extra = []
    for m in _NATIVE_NUM.finditer(blob):
        tens, ones_after, ones, gap, unit = m.groups()
        if not gap and unit in _ROUGH_NEXT:
            continue
        n = (_NATIVE_TENS[tens] + (_NATIVE_ONES[ones_after] if ones_after else 0)) if tens else _NATIVE_ONES[ones]
        extra.append(f"{n}{unit}")
    return blob + (" " + " ".join(extra) if extra else "")


def unsupported_tokens(claim, blob):
    """문장 속 숫자·「」 말 중 근거 글(blob)에 없는 것. 팀 요약의 해석 메모 "(1개월 안으로 읽힘)"은 뺀다.
    숫자 뒤가 단위(11월, 30명)면 단위까지 글자 그대로 있어야 하고, 조사(11까지, 02로)면 숫자만 다른 숫자에 붙지 않은 채 있으면 된다.
    근거의 2026-11-27 은 '11월 27일'로도, '두 곳'은 '2곳'으로도 읽는다."""
    claim = re.sub(r"\([^)]*읽힘\)", "", claim)
    blob = _with_number_forms(_with_date_forms(blob))
    tokens = [t.strip("「」") for t in re.findall(r"[0-9]+[가-힣%]?|「[^」]+」", claim)]

    def ok(t):
        if t in blob:
            return True
        if t[-1] in _PARTICLE and t[:-1].isdigit():
            return re.search(rf"(?<!\d){t[:-1]}(?!\d)", blob) is not None
        return False
    return tokens, [t for t in tokens if not ok(t)]


@dataclass
class Caps:
    agent1_per_candidate: int = 6
    agent2_total: int = 12


@dataclass
class Toolbox:
    """한 회의에 하나. board 는 보드 JSON, utterances 는 [{seq,text,speaker?}], search_fn(query,k)->list[dict]."""
    board: dict
    utterances: list
    search_fn: object = None
    caps: Caps = field(default_factory=Caps)
    alerts: list = field(default_factory=list)
    rechecks: list = field(default_factory=list)
    review_list: list = field(default_factory=list)
    calls: dict = field(default_factory=dict)       # 사람(후보 id 또는 'agent2') -> 호출 수
    scope: str = "agent2"                           # 지금 호출이 어디에 세어지는지
    seen_past: list = field(default_factory=list)   # 이번 회의에서 실제로 검색해 나온 지난 회의록 줄 (충돌 근거는 여기서만)
    names: list = field(default_factory=list)       # 참석자 이름. 담당이 이미 말해졌는지 코드가 확인할 때 쓴다
    now_seq: int = 0                                # 0이 아니면 이 줄 번호까지만 보인다 (회의 중에는 미래를 못 본다)

    # ---- 공통 ----
    def _count(self):
        n = self.calls.get(self.scope, 0) + 1
        limit = self.caps.agent2_total if self.scope == "agent2" else self.caps.agent1_per_candidate
        if n > limit:
            return {"ok": False, "error": f"호출 한도({limit}번)를 넘었어요. 지금까지 모은 것으로 마치세요."}
        self.calls[self.scope] = n
        return None

    def _seq_map(self):
        return {u["seq"]: u for u in self.utterances if not self.now_seq or u["seq"] <= self.now_seq}

    def _bad_seqs(self, seqs):
        m = self._seq_map()
        return [s for s in seqs if s not in m]

    def call(self, name, **args):
        """에이전트 루프가 쓰는 단일 입구. 이름이 도구 목록에 없으면 막는다."""
        if name not in TOOL_NAMES:
            return {"ok": False, "error": f"없는 도구: {name}"}
        over = self._count()
        if over:
            return over
        try:
            return getattr(self, name)(**args)
        except TypeError as e:
            return {"ok": False, "error": f"인자가 맞지 않아요: {e}"}

    # ---- 읽기 ----
    def get_board(self, agenda_id=None):
        ags = self.board.get("agendas", [])
        if agenda_id is not None:
            ags = [a for a in ags if a["agendaId"] == agenda_id]
        slim = [{"agendaId": a["agendaId"], "status": a["status"],
                 "decisionPoints": [{"id": d["decisionPointId"], "status": d["status"], "text": d["decisionText"],
                                     "evidenceSeqs": d["evidenceSeqs"]} for d in a.get("decisionPoints", [])],
                 "todos": [{"id": t["id"], "task": t["task"], "assigneeName": t["assigneeName"],
                            "dueText": t["dueText"], "evidenceSeqs": t["evidenceSeqs"]} for t in a.get("todos", [])]}
                for a in ags]
        return {"ok": True, "basedOnSeq": self.board.get("basedOnSeq"), "agendas": slim}

    def get_utterances(self, seqs=None, after_seq=None, limit=30):
        m = self._seq_map()
        if seqs:
            bad = self._bad_seqs(seqs)
            if bad:
                return {"ok": False, "error": f"없는 줄 번호: {bad}"}
            rows = [m[s] for s in sorted(set(seqs))]
        elif after_seq is not None:
            rows = [u for u in self._seq_map().values() if u["seq"] > after_seq][:limit]
        else:
            return {"ok": False, "error": "seqs 나 after_seq 중 하나는 필요해요"}
        return {"ok": True, "lines": [{"seq": u["seq"], "text": u["text"]} for u in rows[:limit]]}

    def search_past_minutes(self, query, k=5):
        if self.search_fn is None:
            return {"ok": False, "error": "지난 회의록 검색이 연결되지 않았어요"}
        if not (isinstance(query, str) and query.strip()):
            return {"ok": False, "error": "query 가 비었어요"}
        k = max(1, min(int(k), 10))
        hits = self.search_fn(query.strip(), k)
        self.seen_past += [h.get("text", "") for h in hits]
        return {"ok": True, "hits": hits}   # 비어 있으면 "지난 회의록에 없음"이다. 지어내지 않는다.

    def get_open_items(self):
        out = []
        for a in self.board.get("agendas", []):
            for t in a.get("todos", []):
                miss = [n for n, v in (("owner", t["assigneeName"]), ("due", t["dueText"])) if not v]
                if miss:
                    out.append({"id": t["id"], "task": t["task"], "missing": miss, "evidenceSeqs": t["evidenceSeqs"]})
        return {"ok": True, "items": out}

    def get_recent_alerts(self, n=10):
        return {"ok": True, "alerts": self.alerts[-max(1, int(n)):], "rechecks": self.rechecks}

    # ---- ① 기록 ----
    def emit_alert(self, kind, text, evidence_seqs, reason, item_id=None, past_ref=None, missing=None):
        if kind not in ALERT_KINDS:
            return {"ok": False, "error": f"kind 는 {sorted(ALERT_KINDS)} 중 하나"}
        if not evidence_seqs:
            return {"ok": False, "error": "근거 줄(evidence_seqs)이 필요해요"}
        bad = self._bad_seqs(evidence_seqs)
        if bad:
            return {"ok": False, "error": f"없는 줄 번호: {bad}"}
        if not (reason or "").strip():
            return {"ok": False, "error": "왜 알리는지(reason)를 적어야 해요"}
        if FORBIDDEN_IN_ALERT.search(text):
            return {"ok": False, "error": "알림은 확정·공유 표현을 못 써요. '~로 보여요/나왔어요'로 쓰세요"}
        if kind == "conflict" and CONFLICT_PHRASE not in text:
            return {"ok": False, "error": f"충돌은 '{CONFLICT_PHRASE}'로 표현하세요"}
        if kind == "conflict" and not (past_ref and any(past_ref.strip() and past_ref.strip() in t for t in self.seen_past)):
            return {"ok": False, "error": "충돌은 search_past_minutes 로 찾은 지난 회의록 줄을 past_ref 에 그대로 적어야 해요"}
        if kind == "missing_owner_or_due":
            if not missing or not set(missing) <= {"owner", "due"}:
                return {"ok": False, "error": "missing 에 무엇이 비었는지(owner, due) 적어야 해요"}
            m = self._seq_map()
            said = " ".join((speaker_and_text(m[s])[1] if GUARD_SPEECH_ONLY else m[s]["text"]) for s in evidence_seqs if s in m)   # 말한 사람 이름("세아: ")은 담당·기한이 아니다 (ALERT_GUARD_SPEAKER.md)
            if "due" in missing and due_word(said):
                return {"ok": False, "error": f"근거 줄에 기한 표현이 있어요('{due_word(said)}'). 기한이 비었다고 알릴 수 없어요"}
            got = reply_owner(self.utterances, evidence_seqs) if "owner" in missing else None
            if got:
                return {"ok": False, "error": f"{got[1]}줄에 {got[0]}이(가) '{got[2]}'로 답했어요. 그 사람이 담당이라 담당이 비었다고 알릴 수 없어요 "
                                              "(기한만 비었으면 missing 을 [\"due\"] 로)"}
            if "owner" in missing and (SELF_WORDS.search(said) or any(n and n in said for n in self.names)):
                return {"ok": False, "error": "근거 줄에 담당이 이미 나왔어요(이름 또는 '제가'). 담당이 비었다고 알릴 수 없어요"}
            if self.echo_todo(item_id):
                return {"ok": False, "error": "결정을 되풀이한 할 일이에요(팀 보드가 결정을 할 일로 한 번 더 적음). 빈 담당·기한을 알리지 않아요"}
            if self.scan_on_decision(item_id, evidence_seqs):
                return {"ok": False, "error": "근거 줄이 모두 정해진 결정을 말한 줄이에요(팀 보드가 결정으로 적고 할 일은 따로 적지 않음). 빈 담당·기한을 알리지 않아요"}
            prev = self.refers_back(kind, evidence_seqs)
            if prev is not None:
                return {"ok": False, "error": f"첫 근거 줄이 앞 줄의 일을 가리켜요('그건'·'맡을 사람은' 등). 바로 앞 줄에 같은 종류 알림을 이미 냈어요 (알림 {prev})"}
        if any(a["kind"] == kind and a.get("itemId") == item_id and item_id for a in self.alerts):
            return {"ok": False, "error": "같은 항목에 같은 알림을 이미 냈어요"}
        dup = self._same_as_earlier(kind, evidence_seqs, past_ref)
        if dup:
            return {"ok": False, "error": dup}
        rec = {"kind": kind, "text": text, "evidenceSeqs": sorted(set(evidence_seqs)), "reason": reason, "itemId": item_id,
               "pastRef": past_ref, "missing": missing, "atSeq": self.now_seq}
        self.alerts.append(rec)
        return {"ok": True, "alertIndex": len(self.alerts) - 1}

    def echo_todo(self, item_id):
        """알림 대상이 팀 보드 할 일 후보(todo@첫 근거 줄, agent1.candidates 의 이름)이고 그 할 일이 결정을 되풀이한 것인가.
        새 발언 읽기(scan@)·결정 후보(dp@)는 보드 할 일이 없어 대상이 아니다 (wherewe/docs/REVIEW_DECISION_NOISE.md)."""
        m = re.fullmatch(r"todo@(\d+)", item_id or "")
        if not m:
            return False
        k = int(m.group(1))
        return any(t.get("evidenceSeqs") and min(t["evidenceSeqs"]) == k and repeats_decision(t, a)
                   for a in self.board.get("agendas", []) for t in a.get("todos", []))

    def scan_on_decision(self, item_id, evidence_seqs):
        """새 발언 읽기(scan@) 알림의 근거 줄이 모두 보드의 정해진(DECIDED) 결정 근거 줄 안이고,
        결정을 되풀이하지 않은 보드 할 일이 그 줄을 쓰지 않는가 (wherewe/docs/SCAN_ALERT_NOISE.md 규칙 A).
        보드 할 일 후보(todo@)는 할 일 글이 있어 글 겹침으로 가르므로(echo_todo) 여기서 보지 않는다."""
        if not (item_id or "").startswith("scan@") or not evidence_seqs:
            return False
        ev = set(evidence_seqs)
        agendas = self.board.get("agendas", [])
        if not any(ev <= set(d.get("evidenceSeqs") or []) for a in agendas for d in a.get("decisionPoints", []) if d.get("status") == "DECIDED"):
            return False
        return not any(ev & set(t.get("evidenceSeqs") or []) and not repeats_decision(t, a) for a in agendas for t in a.get("todos", []))

    def refers_back(self, kind, evidence_seqs):
        """첫 근거 줄이 '그건·그거·그것·그 일'로 시작하고, 바로 앞 줄로 끝나는 같은 종류 알림이 이미 있으면 그 알림 번호
        (6줄 창 경계에서 잘린 같은 일, wherewe/docs/SCAN_ALERT_NOISE.md 규칙 B). 없으면 None.
        담당·기한 알림은 첫 줄이 '맡을 사람·담당자는·담당은·누가 맡을지'처럼 담당을 아직 안 정했다는 말로 시작해도 같다 (규칙 C, ALERT_OWNER_DEFER_DUP.md)."""
        if not evidence_seqs:
            return None
        first = min(evidence_seqs)
        u = self._seq_map().get(first)
        if not u:
            return None
        if not (REFER_START.search(u["text"]) or (OWNER_DEFER_RULE and kind == "missing_owner_or_due" and OWNER_DEFER_START.search(u["text"]))):
            return None
        return next((i for i, a in enumerate(self.alerts) if a["kind"] == kind and max(a["evidenceSeqs"]) == first - 1), None)

    def _same_as_earlier(self, kind, evidence_seqs, past_ref):
        """이미 낸 알림과 같은 일인지 (12-09 겹침 줄이기). 보드 후보와 새 발언 읽기는 항목 이름이 달라 위 검사로는 못 막는다.
        - 같은 종류이고 근거 줄이 하나라도 겹침
        - 충돌이고 견준 지난 회의록 줄(past_ref)이 같음: 한 회의에서 지난 결정 하나와의 충돌은 한 번만
        새 발언 읽기 6줄 창 경계에서 한 일이 잘려 두 번 알리는 것("섭외도 해야 해요" / "그건 누가 하죠?")도 막아 봤지만,
        규칙을 정할 때 안 본 회의(A2)에서 앞 창의 잡음을 남기고 다음 창의 진짜 할 일을 지워서 넣지 않았다 (wherewe/docs/ALERT_DEDUP.md)."""
        ev = set(evidence_seqs)
        for i, a in enumerate(self.alerts):
            if a["kind"] != kind:
                continue
            if ev & set(a["evidenceSeqs"]):
                return f"같은 줄에 같은 종류 알림을 이미 냈어요 (알림 {i}). 같은 일이면 다시 알리지 마세요"
            if kind == "conflict" and past_ref and (a.get("pastRef") or "").strip() == past_ref.strip():
                return f"같은 지난 회의록 줄과 달라 보인다는 알림을 이미 냈어요 (알림 {i})"
        return None

    def schedule_recheck(self, item_id, after_seq, reason):
        if not (reason or "").strip():
            return {"ok": False, "error": "reason 이 필요해요"}
        last = self.now_seq or max((u["seq"] for u in self.utterances), default=0)
        if after_seq < 0:
            return {"ok": False, "error": "after_seq 가 음수예요"}
        if any(r["itemId"] == item_id for r in self.rechecks):
            return {"ok": False, "error": "이미 다시 보기가 예약돼 있어요"}
        self.rechecks.append({"itemId": item_id, "afterSeq": after_seq, "reason": reason, "createdAtSeq": last})
        return {"ok": True}

    # ---- ② ----
    def verify_citation(self, claim, evidence_seqs):
        """문장 속 숫자·날짜·고유한 말이 근거 줄에 실제로 있는지 글자로 확인한다. 의미 판단은 하지 않는다."""
        bad = self._bad_seqs(evidence_seqs or [])
        if not evidence_seqs or bad:
            return {"ok": False, "error": f"근거 줄이 없거나 잘못됐어요: {bad or '비어 있음'}"}
        m = self._seq_map()
        blob = " ".join(m[s]["text"] for s in evidence_seqs)
        tokens, missing = unsupported_tokens(claim, blob)
        return {"ok": True, "checked": tokens, "missing": missing, "supported": not missing}

    def save_review_list(self, items):
        if not isinstance(items, list) or not items:
            return {"ok": False, "error": "items 는 비어 있지 않은 목록이어야 해요"}
        rows = []
        for it in items:
            if not it.get("target") or not it.get("why"):
                return {"ok": False, "error": "각 항목에 target 과 why 가 필요해요"}
            bad = self._bad_seqs(it.get("evidenceSeqs") or [])
            if bad:
                return {"ok": False, "error": f"없는 줄 번호: {bad}"}
            row = {"kind": it.get("kind", ""), "target": it["target"], "why": it["why"], "evidenceSeqs": it.get("evidenceSeqs") or []}
            if it.get("alsoKinds"):    # 같은 할 일로 묶인 다른 종류 (agent2.merge_same_todo). DB 에는 남기지 않고 평가 채점만 쓴다
                row["alsoKinds"] = list(it["alsoKinds"])
            rows.append(row)
        self.review_list = rows        # 검토 목록은 덮어쓴다. 문장은 쓰지 않는다.
        return {"ok": True, "count": len(rows)}


TOOL_NAMES = ["get_board", "get_utterances", "search_past_minutes", "get_open_items", "get_recent_alerts",
              "emit_alert", "schedule_recheck", "verify_citation", "save_review_list"]
AGENT1_TOOLS = ["get_board", "get_utterances", "search_past_minutes", "get_open_items", "get_recent_alerts",
                "emit_alert", "schedule_recheck"]
AGENT2_TOOLS = ["get_board", "get_utterances", "search_past_minutes", "get_open_items", "get_recent_alerts",
                "verify_citation", "save_review_list"]


DUP_OVERLAP = 0.5                                    # 화면 frontend/src/data/server.ts 의 DUP_OVERLAP 과 같은 값
_ENDING = re.compile(r"\s*(하기로|기로|해야)?\s*(했어요|해요)\.?$")
_MARKS = re.compile(r"[\s「」『』\"'.,!?·:()\[\]]")


def _bigrams(s):
    t = _MARKS.sub("", _ENDING.sub("", (s or "").strip()))
    return {t[i:i + 2] for i in range(len(t) - 1)}


def repeats_decision(todo, agenda):
    """팀 보드 할 일이 같은 안건의 정해진 결정을 되풀이한 것인가. 화면 회의록 초안의 repeatsDecision(#34)을 그대로 옮겼다.
    근거 줄이 결정 하나의 근거 줄 안에 모두 들어가고, 끝말을 뗀 할 일 글의 두 글자 조각 중 결정 글에도 있는 비율이 0.5 이상.
    근거 줄만 보는 decision_echo 는 "결정 값 + 새 행동"(개발용 A6 "푸시를 주 2회 보내고 반응 확인하기")까지 지워서, 글 겹침을 더했다.
    기준은 E2E 보드와 데모 대본에서 정했다: 되풀이 0.44~1.00, 진짜 할 일 0.00~0.38 (wherewe/docs/REVIEW_DECISION_NOISE.md)."""
    ev = set(todo.get("evidenceSeqs") or [])
    tb = _bigrams(todo.get("task"))
    if not ev or not tb:
        return False
    for d in agenda.get("decisionPoints") or []:
        if d.get("status") != "DECIDED" or not d.get("decisionText") or not ev <= set(d.get("evidenceSeqs") or []):
            continue
        if len(tb & _bigrams(d["decisionText"])) / len(tb) >= DUP_OVERLAP:
            return True
    return False


def decision_echo(todo, agenda):
    """팀 보드가 정해진 결정을 할 일로 한 번 더 적은 것: 담당이 없고, 근거 줄이 같은 안건의 정해진(DECIDED) 결정 근거 안에 모두 들어감.
    예) 결정 "MVP에는 … 넣기로" [40,41] → 할 일 "「MVP」에는 … 포함하기" [40]. 지난 할 일로 넘기지 않고(store.board_todos), ②가 이 할 일에 대한 빈 담당 알림도 거른다(agent2)."""
    ev = set(todo.get("evidenceSeqs") or [])
    if not ev or todo.get("assigneeName"):
        return False
    return any(d.get("status") == "DECIDED" and ev <= set(d.get("evidenceSeqs") or []) for d in agenda.get("decisionPoints") or [])
