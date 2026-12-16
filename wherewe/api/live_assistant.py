"""① 회의 중 도우미 자동 동작. 안건 보드가 새로 저장될 때마다 후보를 찾아 ① 을 돌리고, 결과를 DB 에 남긴다.

흐름:
  1) 팀 AI 서버가 보드를 PUT → 라우터가 DB 에 저장('stored')한 뒤 notify(회의) 를 부른다 (응답은 기다리지 않는다)
  2) 일꾼 스레드가 회의별로 '가장 최신 보드 하나'만 처리한다 (처리 중에 보드가 여러 번 와도 한 번으로 합친다).
     (12-15) 일꾼은 최대 workers 개, 한 회의는 한 번에 한 일꾼만 (docs/LOAD_CHECK.md 6절)
  3) 처리: 최신 보드·발언을 DB 에서 읽고 → agent1.step(board) → 새 알림은 wherewe_alerts, 새 보류는 wherewe_rechecks 에 저장
     후보마다 내린 판단(알림·보류·안 함과 이유)은 wherewe_assistant_decisions 에 저장 (화면 E1 용. ② 는 읽지 않는다)
     모델을 부르거나 알림·보류·판단이 생긴 때만 실행 기록(wherewe_agent_runs)과 도구 호출을 남긴다
     scan=True 면 같은 실행 안에서 새 발언 읽기(agent1.scan)도 한다: 보드가 이미 읽은 줄(basedOnSeq)까지 6줄씩.
     팀 보드가 빠뜨린 할 일(회의 끝 "할 일 정리"처럼 팀 서버가 안건 없음으로 뺀 줄)을 ① 이 직접 읽는 길이다 (12-09)
     (12-15) 보드를 기다리는 데 상한을 둔다: 들어온 지 scan_wait_s(기본 45초)가 지난 줄도 읽는다. 발언이 저장되면 heard() 로
     들어온 시각을 받고, 그 줄이 기다림을 넘길 때 다시 깨어나 새 보드가 없어도 새 발언 읽기만 한다 (docs/LIVE_SCAN_WAIT.md)
  4) 회의가 끝나면 finish(회의) 가 남은 발언을 읽고(scan=True 일 때, 6줄이 안 돼도) 남은 보류를 마무리한다 (on_end 훅이 ② 보다 먼저 부른다)
     마무리는 늘 실행 기록을 하나 만들고, 마지막 도구 호출 자리에 'end_of_meeting'(끝까지 보류로 남은 후보, 모델 오류 수)을 적는다.
     ② 는 이 표시가 있어야 ① 의 기록(알림·보류)을 믿고 넘겨받는다 (store.assistant_record)

회의마다 Agent1 상태(본 후보·보류·판단 횟수)는 메모리에만 있다. 서버를 다시 켜면 그 회의의 상태는 사라지고,
이미 알린 알림은 DB 에 남아 있지만 '안 함'으로 끝낸 후보는 다시 판단될 수 있다.
"""
import logging
import time
from datetime import datetime, timezone
import threading
from dataclasses import dataclass, field

from . import store
from .real_ai import _Counting
from ..agents.agent1 import Agent1
from ..agents.tools import Toolbox

log = logging.getLogger("wherewe.live")


@dataclass
class _TracedToolbox(Toolbox):
    """도구 호출을 순서대로 모아 둔다 (실행 기록의 tool_calls 로 옮겨 적는다)."""
    trace: list = field(default_factory=list)

    def call(self, name, **args):
        res = super().call(name, **args)
        self.trace.append((name, args, res))
        return res


class _Session:
    def __init__(self, agent, tb, counter):
        self.agent, self.tb, self.counter = agent, tb, counter
        self.last_version = -1             # 마지막으로 처리한 보드의 version (같은 줄까지의 보드라도 내용이 바뀌면 version 이 오른다)
        self.saved_alerts = 0
        self.saved_rechecks = set()
        self.saved_log = 0                 # agent1.log 중 DB 에 옮겨 적은 판단 수
        self.scanned_seq = 0               # 새 발언 읽기로 읽은 마지막 줄 번호
        self.restored = None               # 서버를 다시 켠 뒤 DB 에서 되살린 상태 (다음 실행 기록에 한 번 남김)
        self.lock = threading.Lock()


SCAN_WINDOW = 6          # 새 발언 읽기 창 크기 (평가 실행기 run_agent1 --scan 과 같다)
SCAN_WAIT_S = 45.0       # 보드가 안 따라와도 이만큼 지난 줄은 읽는다. E2E 12회의에서 보드가 따라온 창의 중간값 41초 (LIVE_SCAN_WAIT.md)


class LiveAssistant:
    def __init__(self, pool, llm_factory, search=None, mode="fixed", agent_factory=None, scan=False, scan_wait_s=SCAN_WAIT_S,
                 clock=time.monotonic, workers=4):
        """llm_factory() -> (llm, timeout_s). search(workspace_id, docs, query, k) -> hits (RagSearch 와 같은 모양).
        scan: 새 발언 읽기도 할지. 서버(app.py)는 기본으로 켠다 (WHEREWE_ASSISTANT_SCAN=0 이면 끔).
        scan_wait_s: 보드가 읽지 않은 줄도 들어온 지 이만큼 지나면 읽는다. 0 이면 보드만 기다린다 (12-09 방식)."""
        assert mode in ("agent", "fixed")
        self.pool, self.llm_factory, self.search, self.mode, self.scan = pool, llm_factory, search, mode, scan
        self.scan_wait_s, self.clock = scan_wait_s, clock
        self.agent_factory = agent_factory or Agent1
        self._sessions, self._pending = {}, []
        self._heard, self._timers = {}, {}             # 회의 -> {줄 번호: 들어온 시각}, 회의 -> 다시 깨울 타이머
        self._heard_lock = threading.Lock()
        self._done = set()                             # 마무리(finish)한 회의
        self._cv = threading.Condition()
        # (12-15) 일꾼 여러 개: 한 회의는 한 번에 한 일꾼만 (docs/LOAD_CHECK.md 6절). 예전에는 하나라 회의가 많으면 줄을 섰다
        self.workers = max(1, int(workers))
        self._active, self._threads = set(), []
        self._search_lock = threading.Lock()           # 지난 회의록 검색은 연결 하나를 같이 쓴다

    # ---------- 깨우기 ----------
    def notify(self, meeting_id):
        with self._cv:
            if meeting_id not in self._pending:
                self._pending.append(meeting_id)
            self._threads = [t for t in self._threads if t.is_alive()]
            if len(self._threads) < self.workers:
                t = threading.Thread(target=self._loop, name=f"wherewe-live-assistant-{len(self._threads)}", daemon=True)
                self._threads.append(t)
                t.start()
            self._cv.notify_all()

    def heard(self, meeting_id, seqs):
        """발언이 새로 저장됐을 때 (라우터가 부른다). 줄마다 들어온 시각을 적고, 기다림이 끝나는 때 다시 깨운다."""
        if not (self.scan and self.scan_wait_s > 0 and seqs):
            return
        now = self.clock()
        with self._heard_lock:
            got = self._heard.setdefault(meeting_id, {})
            for q in seqs:
                got.setdefault(int(q), now)
            old = self._timers.get(meeting_id)
            if old is not None and old.is_alive():
                return                                    # 이미 걸린 타이머가 깨어나 다음 타이머를 건다
            self._arm(meeting_id, self.scan_wait_s)

    def _arm(self, meeting_id, delay):
        t = threading.Timer(max(delay, 0.0), self._wake, args=(meeting_id,))
        t.daemon = True
        self._timers[meeting_id] = t
        t.start()

    def _wake(self, meeting_id):
        """기다림이 끝난 줄이 생긴 때. 깨운 뒤, 아직 기다리는 줄이 있으면 그 줄의 때에 맞춰 다시 건다."""
        self.notify(meeting_id)
        now = self.clock()
        with self._heard_lock:
            got = self._heard.get(meeting_id) or {}
            waiting = [t for t in got.values() if t + self.scan_wait_s > now]
            if waiting:
                self._arm(meeting_id, min(waiting) + self.scan_wait_s - now)
            else:
                self._timers.pop(meeting_id, None)

    def _forget(self, meeting_id):
        with self._heard_lock:
            self._heard.pop(meeting_id, None)
            t = self._timers.pop(meeting_id, None)
        if t is not None:
            t.cancel()

    def wait_idle(self, timeout=60.0, meeting_id=None):
        """처리할 것이 없을 때까지 기다린다. meeting_id 를 주면 그 회의만 (다른 회의 처리는 기다리지 않는다)."""
        with self._cv:
            if meeting_id is None:
                return self._cv.wait_for(lambda: not self._pending and not self._active, timeout)
            return self._cv.wait_for(lambda: meeting_id not in self._pending and meeting_id not in self._active, timeout)

    def _next(self):
        return next((m for m in self._pending if m not in self._active), None)

    def _loop(self):
        while True:
            with self._cv:
                if not self._cv.wait_for(lambda: self._next() is not None, timeout=30.0):
                    return                                   # 30초 동안 일이 없으면 이 일꾼을 접는다
                mid = self._next()
                self._pending.remove(mid)
                self._active.add(mid)
            try:
                self.process(mid)
            except Exception as e:
                log.error("① 처리 실패 meeting=%s error=%s", mid, type(e).__name__)
            finally:
                with self._cv:
                    self._active.discard(mid)
                    self._cv.notify_all()

    # ---------- 처리 ----------
    def _session(self, conn, meeting_id, lines):
        s = self._sessions.get(meeting_id)
        if s is None:
            llm, timeout = self.llm_factory()
            counter = _Counting(llm)
            docs = store.earlier_minutes(conn, meeting_id)
            m = store.get_meeting(conn, meeting_id)
            ws = m["workspace_id"] if m else 1
            search_fn = None
            if docs and self.search is not None:
                def search_fn(query, k, _docs=docs, _ws=ws):
                    try:
                        with self._search_lock:
                            return self.search(_ws, _docs, query, k)
                    except Exception as e:                    # 검색이 안 되면 지난 회의록 근거 없이 계속한다
                        log.error("① 지난 회의록 검색 실패 meeting=%s error=%s", meeting_id, type(e).__name__)
                        return []
            tb = _TracedToolbox([], [], search_fn=search_fn)
            s = _Session(self.agent_factory(counter, tb, mode=self.mode, timeout_s=timeout), tb, counter)
            self._restore(conn, meeting_id, s)
            self._sessions[meeting_id] = s
        tb = s.tb
        tb.utterances = lines
        names = sorted({u["speaker"] for u in lines if u.get("speaker")})
        tb.names = names
        return s

    def _restore(self, conn, meeting_id, s):
        """서버를 다시 켠 뒤 처음 만드는 세션이면, DB 에 남은 ① 기록으로 메모리 상태를 되살린다 (docs/ASSISTANT_RESTART.md).
        되살릴 기록이 없으면(처음 보는 회의) 아무것도 하지 않는다. 시험용 가짜 ① 의 기록은 보지 않는다."""
        real = _real_runs(conn, meeting_id)
        if not real:
            return
        tb, agent = s.tb, s.agent
        tb.alerts = [{"kind": a["kind"], "text": a["text"], "evidenceSeqs": list(a["evidenceSeqs"]), "reason": a["reason"],
                      "itemId": a["itemId"], "pastRef": a["pastRef"], "missing": a["missing"], "atSeq": a["atSeq"]}
                     for a in store.list_alerts(conn, meeting_id) if a["runId"] in real]
        s.saved_alerts = len(tb.alerts)
        last = {}
        for d in store.list_decisions(conn, meeting_id):
            if d["runId"] not in real:
                continue
            if d["itemType"] == "scan":
                s.scanned_seq = max(s.scanned_seq, d["atSeq"] or 0)
                continue
            last[d["itemKey"]] = d["decision"]
            agent.evals[d["itemKey"]] = agent.evals.get(d["itemKey"], 0) + 1
        agent.handled = {k for k, v in last.items() if v in ("알림", "안 함")}
        agent.held = {k for k, v in last.items() if v == "보류"}
        rcs = [r for r in store.list_rechecks(conn, meeting_id) if r["runId"] in real]
        s.saved_rechecks = {r["itemId"] for r in rcs}
        tb.rechecks = [{"itemId": r["itemId"], "afterSeq": r["afterSeq"], "reason": r["reason"], "createdAtSeq": r["createdAtSeq"]}
                       for r in rcs if r["itemId"] in agent.held]
        s.restored = {"alerts": len(tb.alerts), "handled": len(agent.handled), "held": len(agent.held), "scannedSeq": s.scanned_seq}
        log.warning("① 상태 되살림 meeting=%s alerts=%s handled=%s held=%s scanned=%s", meeting_id, len(tb.alerts),
                    len(agent.handled), len(agent.held), s.scanned_seq)

    def _read(self, conn, meeting_id):
        b = store.get_board(conn, meeting_id, "agenda_board")
        lines = [{"seq": u["seq"], "text": u["text"], "speaker": u.get("speaker")}
                 for u in store.utterances(conn, meeting_id, limit=100000)]
        return b, lines

    def process(self, meeting_id):
        """가장 최신 보드 하나를 처리한다. 이미 처리한 보드(version 이 같거나 작음)면 후보 판단은 건너뛰고,
        기다림이 끝난 줄로 새 발언 읽기 창이 찼으면 그것만 읽는다."""
        with self.pool.connection() as conn:
            b, lines = self._read(conn, meeting_id)
            if not b:
                return None
            if meeting_id in self._done:                 # 마무리한 회의: 늦게 깬 타이머가 새 세션으로 창을 다시 읽지 않게
                return None
            s = self._session(conn, meeting_id, lines)
            with s.lock:
                board = b["payload"]
                new_board = b["version"] > s.last_version
                upto = self._readable(meeting_id, lines, board.get("basedOnSeq") or 0)
                if not new_board and not self._window_ready(s, lines, upto):
                    return None
                def act():
                    if new_board:
                        s.agent.step(board)
                    self._scan(s, lines, board, upto, final=False)
                return self._run(conn, meeting_id, s, act, b["version"] if new_board else None)

    def _readable(self, meeting_id, lines, based_on):
        """회의 중 새 발언 읽기가 읽어도 되는 마지막 줄: 보드가 읽은 줄, 또는 그 뒤로 끊김 없이 들어온 지 scan_wait_s 가 지난 줄."""
        upto = based_on
        if not (self.scan and self.scan_wait_s > 0):
            return upto
        now = self.clock()
        with self._heard_lock:
            got = dict(self._heard.get(meeting_id) or {})
        for u in sorted(lines, key=lambda x: x["seq"]):
            if u["seq"] <= upto:
                continue
            t = got.get(u["seq"])
            if t is None or now - t < self.scan_wait_s:
                break                                     # 들어온 시각을 모르는 줄(서버 재시작)은 예전처럼 보드를 기다린다
            upto = u["seq"]
        return upto

    def _window_ready(self, s, lines, upto):
        return self.scan and len([u for u in lines if s.scanned_seq < u["seq"] <= upto]) >= SCAN_WINDOW

    def finish(self, meeting_id, wait_s=60.0):
        """회의가 끝났을 때. 처리 중인 보드를 먼저 기다린 뒤, 남은 보류를 알림 또는 안 함으로 마무리한다."""
        self.wait_idle(wait_s, meeting_id)              # 그 회의의 처리만 기다린다 (다른 회의는 다른 일꾼이 계속)
        again = meeting_id in self._done
        self._done.add(meeting_id)                       # 이 뒤로는 보드·타이머가 와도 다시 처리하지 않는다
        self._forget(meeting_id)
        with self.pool.connection() as conn:
            b, lines = self._read(conn, meeting_id)
            s = self._sessions.get(meeting_id)
            if not b or (s is None and (again or _finished(conn, meeting_id) or not _real_runs(conn, meeting_id))):
                return None        # 한 번도 처리한 적 없거나 이미 마무리함. 다시 켠 뒤 보드 없이 끝났으면 아래 _session 이 DB 에서 되살린다
            s = self._session(conn, meeting_id, lines)
            with s.lock:
                def act():
                    self._scan(s, lines, b["payload"], None, final=True)      # 더 들을 말이 없으니 남은 줄을 다 읽는다
                    s.agent.finish(b["payload"])
                out = self._run(conn, meeting_id, s, act, None, end=True)
            self._sessions.pop(meeting_id, None)
            return out

    def late(self, meeting_id):
        """마무리한 회의에 팀의 마지막 보드가 늦게 왔을 때 (docs/LATE_TEAM_FINISH.md). DB 에서 상태를 되살려
        그 보드의 새 후보만 마무리 판단하고 마무리 표시를 다시 남긴다. 마무리한 적 없는 회의는 건드리지 않는다."""
        with self.pool.connection() as conn:
            b, lines = self._read(conn, meeting_id)
            if not b or not _finished(conn, meeting_id):
                return None
            self._sessions.pop(meeting_id, None)              # 늘 DB 에서 새로 되살린다
            s = self._session(conn, meeting_id, lines)
            with s.lock:
                out = self._run(conn, meeting_id, s, lambda: s.agent.finish_late(b["payload"]), None, end=True)
            self._sessions.pop(meeting_id, None)
            return out

    def _scan(self, s, lines, board, upto, final):
        """아직 안 읽은 발언을 6줄 창으로 읽는다. 회의 중에는 읽어도 되는 줄(upto: 보드가 읽은 줄, 또는 기다림이 끝난 줄)까지 6줄이 찬 창만,
        끝날 때(final)는 남은 줄을 모두 (마지막 창은 6줄이 안 될 수 있다)."""
        if not self.scan:
            return
        while True:
            new = [u for u in lines if u["seq"] > s.scanned_seq and (final or u["seq"] <= upto)]
            if not new or (len(new) < SCAN_WINDOW and not final):
                return
            win = new[:SCAN_WINDOW]
            s.scanned_seq = win[-1]["seq"]              # 먼저 올려 둔다: 창 하나가 터져도 같은 창을 되풀이하지 않는다
            s.agent.scan(win, board)

    def _run(self, conn, meeting_id, s, action, version, end=False):
        calls0, trace0 = s.counter.calls, len(s.tb.trace)
        in0, out0 = s.counter.input_tokens, s.counter.output_tokens
        started = datetime.now(timezone.utc)                 # 기록은 판단 뒤에 남기므로 시작 시각을 따로 잡는다
        error = None
        try:
            action()
        except Exception as e:                               # 총 호출 상한 등. 여기까지 만든 알림은 남긴다
            error = type(e).__name__
            log.error("① 실행 오류 meeting=%s error=%s", meeting_id, error)
        if version is not None:
            s.last_version = max(s.last_version, version)
        new_alerts = s.tb.alerts[s.saved_alerts:]
        new_rechecks = [r for r in s.tb.rechecks if r["itemId"] not in s.saved_rechecks]
        new_log = list(getattr(s.agent, "log", [])[s.saved_log:])
        llm_calls = s.counter.calls - calls0
        if not (new_alerts or new_rechecks or new_log or llm_calls or error or end):
            return None
        kind = "assistant_agent" if self.mode == "agent" else "assistant_fixed"
        run_id = store.start_run(conn, kind, meeting_id, getattr(s.counter.llm, "model", None) or "unset", started_at=started)
        trace = s.tb.trace[trace0:]
        if s.restored:                                       # 다시 켠 뒤 첫 실행: 무엇을 되살렸는지 첫 도구 줄로 남긴다
            trace, s.restored = [("restore_state", {}, s.restored)] + trace, None
        for i, (tool, args, res) in enumerate(trace, 1):
            store.log_tool_call(conn, run_id, i, tool, _jsonable(args), _jsonable(res))
        for a in new_alerts:
            store.add_alert(conn, meeting_id, run_id, a)
        for r in new_rechecks:
            store.add_recheck(conn, meeting_id, run_id, r)
            s.saved_rechecks.add(r["itemId"])
        s.saved_alerts = len(s.tb.alerts)
        for d in new_log:
            store.add_decision(conn, meeting_id, run_id, {**d, "itemText": _item_text(s.tb.board, d.get("key"))})
        s.saved_log += len(new_log)
        if end:                                              # ② 가 읽는 마무리 표시 (실제 도구 호출은 아니다)
            store.log_tool_call(conn, run_id, len(trace) + 1, "end_of_meeting", {},
                                {"held": sorted(getattr(s.agent, "held", ())),
                                 "modelErrors": getattr(s.agent, "model_errors", 0)}, error)
        store.finish_run(conn, run_id, "failed" if error else "done", "error" if error else "finished",
                         llm_calls=llm_calls, tool_calls=len(trace), error=error,
                         input_tokens=s.counter.input_tokens - in0, output_tokens=s.counter.output_tokens - out0)
        return {"runId": run_id, "alerts": len(new_alerts), "rechecks": len(new_rechecks), "error": error}


def _real_runs(conn, meeting_id):
    """그 회의의 ① 실행 번호들 (시험용 가짜 ① 제외)."""
    return {r["id"] for r in store._all(conn, "SELECT id FROM wherewe_agent_runs WHERE meeting_id = %s AND kind IN "
                                              "('assistant_fixed', 'assistant_agent') AND stop_reason IS DISTINCT FROM 'fake'",
                                        (meeting_id,))}


def _finished(conn, meeting_id):
    """① 마무리 표시(end_of_meeting)가 이미 있는가."""
    return store._one(conn, "SELECT 1 AS ok FROM wherewe_tool_calls c JOIN wherewe_agent_runs r ON r.id = c.run_id "
                            "WHERE r.meeting_id = %s AND c.tool = 'end_of_meeting' LIMIT 1", (meeting_id,)) is not None


def _item_text(board, key):
    """후보 이름(todo@3, dp@12)이 가리키는 보드 항목 글. agents/agent1.candidates 의 이름 규칙을 거꾸로 따른다."""
    key = str(key or "")
    for a in (board or {}).get("agendas", []):
        for t in a.get("todos", []):
            ev = t.get("evidenceSeqs") or []
            if key == (f"todo@{min(ev)}" if ev else f"todo:{t.get('task')}"):
                return t.get("task")
        for d in a.get("decisionPoints", []):
            if key == f"dp@{d.get('decisionPointId')}":
                return d.get("decisionText")
    return None


def _jsonable(x):
    import json
    try:
        json.dumps(x)
        return x
    except TypeError:
        return json.loads(json.dumps(x, default=str))
