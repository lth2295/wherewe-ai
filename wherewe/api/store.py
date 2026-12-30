"""wherewe_ 표 읽고 쓰기. conn 은 autocommit 연결이고, 여러 줄을 한꺼번에 쓰는 곳은 conn.transaction() 안에서 쓴다.
SQL 은 전부 여기에 둔다 (라우트는 SQL 을 모른다)."""
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from ..agents.tools import decision_echo

BOARD_KINDS = ("live_summary", "agenda_classification", "agenda_board")
MEETING_COLS = ("id, workspace_id, series, title, meeting_date, status, host, agendas, minutes_doc_id, started_at, ended_at, created_at, "
                "carry_over AS \"carryOver\", planned")
MINUTES_COLS = ("status, template_name AS \"templateName\", doc, version, updated_at AS \"updatedAt\", "
                "confirmed_at AS \"confirmedAt\", rag_status AS \"ragStatus\", rag_error AS \"ragError\"")


def _all(conn, sql, params=()):
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return cur.fetchall()


def _one(conn, sql, params=()):
    rows = _all(conn, sql, params)
    return rows[0] if rows else None


# ---- 회의·발언 ----
def create_meeting(conn, title, series=None, meeting_date=None, workspace_id=1, host=None, agendas=None, carry_over=None, planned=False):
    """carry_over: 회의 준비에서 고른 앞 회의 할 일 {"meetingId", "done": [할 일 글]} (없으면 None = 전부 이어서).
    planned: 시작 전에 미리 만들어 둔 회의 (회의 비서)."""
    return _one(conn, f"INSERT INTO wherewe_meetings (workspace_id, series, title, meeting_date, host, agendas, carry_over, planned) "
                      f"VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING {MEETING_COLS}",
                (workspace_id, series, title, meeting_date, host, Jsonb(agendas or []),
                 Jsonb(carry_over) if carry_over is not None else None, planned))


def update_plan(conn, meeting_id, title, series, agendas, carry_over, planned):
    """미리 만들어 둔 회의를 회의 준비 화면에서 고치거나(planned 그대로) 시작한다(planned=False). 이미 시작했거나 그런 회의가 아니면 None."""
    return _one(conn, f"UPDATE wherewe_meetings SET title = %s, series = %s, agendas = %s, carry_over = %s, planned = %s "
                      f"WHERE id = %s AND planned RETURNING {MEETING_COLS}",
                (title, series, Jsonb(agendas), Jsonb(carry_over) if carry_over is not None else None, planned, meeting_id))


def get_meeting(conn, meeting_id):
    return _one(conn, f"SELECT {MEETING_COLS} FROM wherewe_meetings WHERE id = %s", (meeting_id,))


def list_meetings(conn, workspace_id=1, limit=50):
    """회의 목록. 회의록이 있으면 그 상태와 version 도 붙인다 (없으면 null)."""
    return _all(conn, f"SELECT {MEETING_COLS}, "
                      f"(SELECT n.status FROM wherewe_minutes n WHERE n.meeting_id = wherewe_meetings.id) AS minutes_status, "
                      f"(SELECT n.version FROM wherewe_minutes n WHERE n.meeting_id = wherewe_meetings.id) AS minutes_version "
                      f"FROM wherewe_meetings WHERE workspace_id = %s ORDER BY id DESC LIMIT %s", (workspace_id, limit))


def add_utterances(conn, meeting_id, lines):
    """같은 줄 번호는 다시 넣어도 무시한다. 새로 들어간 줄 수를 돌려준다."""
    added = 0
    with conn.transaction(), conn.cursor() as cur:
        for ln in lines:
            cur.execute("INSERT INTO wherewe_utterances (meeting_id, seq, start_ms, end_ms, speaker, text) "
                        "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                        (meeting_id, ln["seq"], ln.get("startMs"), ln.get("endMs"), ln.get("speaker"), ln["text"]))
            added += cur.rowcount
    return added


def utterances(conn, meeting_id, after_seq=0, limit=500):
    return _all(conn, "SELECT seq, start_ms AS \"startMs\", end_ms AS \"endMs\", speaker, text FROM wherewe_utterances "
                      "WHERE meeting_id = %s AND seq > %s ORDER BY seq LIMIT %s", (meeting_id, after_seq, limit))


def mark_ended(conn, meeting_id):
    """회의 끝 알림을 받았을 때 상태를 ended 로 바꾼다 (이미 ended 면 시각은 그대로)."""
    cur = conn.execute("UPDATE wherewe_meetings SET status = 'ended', ended_at = COALESCE(ended_at, now()) "
                       "WHERE id = %s AND status <> 'ended'", (meeting_id,))
    return bool(cur.rowcount)


def set_minutes_doc(conn, meeting_id, doc_id):
    """회의와 팀 RAG 문서(rag_documents.doc_id)를 이어 준다. doc_id 를 None 으로 주면 연결을 푼다."""
    cur = conn.execute("UPDATE wherewe_meetings SET minutes_doc_id = %s WHERE id = %s", (doc_id, meeting_id))
    return bool(cur.rowcount)


# ---- 회의록 본문 ----
def get_minutes(conn, meeting_id):
    return _one(conn, f"SELECT {MINUTES_COLS} FROM wherewe_minutes WHERE meeting_id = %s", (meeting_id,))


def save_minutes(conn, meeting_id, doc, status, template_name, base_version):
    """회의록을 저장한다. 돌려주는 값: (결과, 저장 뒤 또는 지금 서버에 있는 회의록).
    결과는 saved | conflict (base_version 이 지금 version 과 다름) | confirmed (이미 확정이라 못 고침).
    처음 저장은 base_version 을 None(또는 0)으로 준다. 확정으로 바꾸는 저장도 같은 규칙을 따른다."""
    confirmed_at = "now()" if status == "confirmed" else "NULL"
    with conn.transaction():
        now = _one(conn, "SELECT status, version FROM wherewe_minutes WHERE meeting_id = %s FOR UPDATE", (meeting_id,))
        if now is None:
            if base_version:
                return "conflict", None
            row = _one(conn, f"INSERT INTO wherewe_minutes (meeting_id, status, template_name, doc, version, confirmed_at) "
                             f"VALUES (%s, %s, %s, %s, 1, {confirmed_at}) ON CONFLICT DO NOTHING RETURNING {MINUTES_COLS}",
                       (meeting_id, status, template_name, Jsonb(doc)))
            return ("saved", row) if row else ("conflict", get_minutes(conn, meeting_id))
        if now["status"] == "confirmed":
            return "confirmed", get_minutes(conn, meeting_id)
        if base_version != now["version"]:
            return "conflict", get_minutes(conn, meeting_id)
        row = _one(conn, f"UPDATE wherewe_minutes SET status = %s, template_name = %s, doc = %s, version = version + 1, "
                         f"updated_at = now(), confirmed_at = {confirmed_at} WHERE meeting_id = %s RETURNING {MINUTES_COLS}",
                   (status, template_name, Jsonb(doc), meeting_id))
        return "saved", row


def set_minutes_rag(conn, meeting_id, status, error=None):
    """확정 회의록을 팀 RAG 에 보낸 상태를 적는다 (sent | not_sent). 0007 마이그레이션 참고."""
    conn.execute("UPDATE wherewe_minutes SET rag_status = %s, rag_error = %s, rag_at = now() WHERE meeting_id = %s",
                 (status, error, meeting_id))


def minutes_rag_result(conn, meeting_id, version, ready, doc_id, error=None):
    """팀 RAG 처리 결과(콜백)를 적는다. 지금 확정본의 version 과 같을 때만 적고, ready 면 회의와 RAG 문서를 잇는다.
    적었으면 True, 모르는 회의이거나 옛 version 이면 False."""
    with conn.transaction():
        cur = conn.execute("UPDATE wherewe_minutes SET rag_status = %s, rag_error = %s, rag_at = now() "
                           "WHERE meeting_id = %s AND version = %s AND status = 'confirmed'",
                           ("ready" if ready else "failed", error, meeting_id, version))
        if not cur.rowcount:
            return False
        if ready:
            set_minutes_doc(conn, meeting_id, doc_id)
    return True


# 같은 모임 안에서 "앞선 회의" 규칙. 날짜가 둘 다 있으면 날짜로, 같은 날이거나 한쪽이라도 날짜가 없으면 만든 순서(id)로 가른다.
_EARLIER = ("w.id <> %s AND (CASE WHEN %s::date IS NOT NULL AND w.meeting_date IS NOT NULL AND w.meeting_date <> %s::date "
            "THEN w.meeting_date < %s::date ELSE w.id < %s END)")


def _earlier_args(m):
    return (m["id"], m["meeting_date"], m["meeting_date"], m["meeting_date"], m["id"])


def earlier_minutes(conn, meeting_id):
    """지난 회의록 검색 범위: 같은 작업공간·같은 모임(series)에서 이 회의보다 앞서고 회의록 문서가 이어진 회의.
    앞뒤는 _EARLIER 규칙. series 가 없으면 빈 목록 (범위를 모르니 보지 않는다)."""
    m = get_meeting(conn, meeting_id)
    if m is None or not m["series"]:
        return []
    return _all(conn, "SELECT w.id, w.title, w.meeting_date AS \"meetingDate\", w.minutes_doc_id AS \"docId\" FROM wherewe_meetings w "
                      "WHERE w.workspace_id = %s AND w.series = %s AND w.minutes_doc_id IS NOT NULL AND " + _EARLIER +
                      " ORDER BY w.meeting_date NULLS LAST, w.id",
                (m["workspace_id"], m["series"], *_earlier_args(m)))


_PREV_SQL = ("SELECT w.id, w.title, b.payload, n.doc FROM wherewe_meetings w "
             "LEFT JOIN wherewe_boards b ON b.meeting_id = w.id AND b.kind = 'agenda_board' "
             "LEFT JOIN wherewe_minutes n ON n.meeting_id = w.id AND n.status = 'confirmed' "
             "WHERE w.workspace_id = %s AND w.series = %s AND (b.meeting_id IS NOT NULL OR n.meeting_id IS NOT NULL)")


def _todos_of(prev):
    if prev is None:
        return None
    if prev["doc"] is not None:
        return {"meetingId": prev["id"], "title": prev["title"], "source": "minutes", "todos": minutes_todos(prev["doc"])}
    return {"meetingId": prev["id"], "title": prev["title"], "source": "board", "todos": board_todos(prev["payload"])}


def previous_todos(conn, meeting_id):
    """바로 앞 회의(같은 작업공간·같은 모임, earlier_minutes 와 같은 앞뒤 규칙)의 할 일. 확정 회의록이나 안건 보드가 있는 회의만 본다.
    그 회의에 확정 회의록이 있으면 회의록의 할 일(사람이 고친 담당·기한 포함)을, 없으면 마지막 안건 보드의 할 일을 쓴다.
    초안(draft) 회의록은 아직 사람이 확인하지 않았으므로 쓰지 않는다.
    없으면 None. 할 일 글에는 담당·기한을 붙인다 (② 가 오늘 어떻게 됐는지 판단할 때 읽는다). source 는 minutes | board."""
    m = get_meeting(conn, meeting_id)
    if m is None or not m["series"]:
        return None
    return _todos_of(_one(conn, _PREV_SQL + " AND " + _EARLIER + " ORDER BY w.meeting_date DESC NULLS LAST, w.id DESC LIMIT 1",
                          (m["workspace_id"], m["series"], *_earlier_args(m))))


def latest_series_todos(conn, series, workspace_id=1):
    """회의를 만들기 전(회의 준비 A4)에 보여 줄 앞 회의 할 일: 그 모임에서 가장 나중 회의 (previous_todos 와 같은 고르기·같은 모양).
    새 회의는 오늘 날짜에 가장 나중에 만들어지므로, 만든 뒤 previous_todos 가 고르는 회의와 같다."""
    if not series:
        return None
    return _todos_of(_one(conn, _PREV_SQL + " ORDER BY w.meeting_date DESC NULLS LAST, w.id DESC LIMIT 1", (workspace_id, series)))


def carry_todos(conn, meeting_id):
    """② 에 넘길 앞 회의 할 일. 회의 준비에서 [끝남]으로 고른 할 일은 뺀다 (skipped 에 개수).
    고른 뒤 앞 회의가 바뀌었으면(그사이 다른 회의가 끼었으면) 고른 것을 쓰지 않고 전부 넘긴다."""
    prev = previous_todos(conn, meeting_id)
    if prev is None:
        return None
    carry = (get_meeting(conn, meeting_id) or {}).get("carryOver") or {}
    done = set(carry.get("done") or []) if carry.get("meetingId") == prev["meetingId"] else set()
    todos = [t for t in prev["todos"] if t not in done]
    return {**prev, "todos": todos, "skipped": len(prev["todos"]) - len(todos)}


def _with_owner_due(task, owner, due):
    extra = [f"담당 {owner}"] if owner else []
    if due:
        extra.append(f"기한 {due}")
    return task + (f" ({', '.join(extra)})" if extra else "")


def minutes_todos(doc):
    """확정 회의록(화면의 MinutesSection[])의 할 일 글 목록. 제목에 "할 일"이 들어간 절의 줄은 모두(사람이 직접 쓴 줄 포함),
    다른 절은 할 일 표시(isTodo)가 있는 줄만. 빈 줄은 뺀다. 모양은 board_todos 와 같다."""
    todos = []
    for sec in doc or []:
        todo_sec = "할 일" in (sec.get("title") or "")
        for it in sec.get("items") or []:
            task = (it.get("text") or "").strip()
            if task and (todo_sec or it.get("isTodo")):
                todos.append(_with_owner_due(task, (it.get("owner") or "").strip(), (it.get("due") or "").strip()))
    return todos


def board_todos(payload):
    """안건 보드의 할 일 글 목록. 담당·기한이 있으면 붙인다. 결정을 다시 적은 것(decision_echo)은 뺀다.
    (평가 wherewe/eval/review_server.py 도 같은 함수를 쓴다)"""
    todos = []
    for a in (payload or {}).get("agendas") or []:
        for t in a.get("todos") or []:
            task = (t.get("task") or "").strip()
            if not task or decision_echo(t, a):
                continue
            todos.append(_with_owner_due(task, t.get("assigneeName"), t.get("dueText")))
    return todos


# ---- 팀 AI 서버가 PUT 한 결과 ----
def save_board(conn, meeting_id, kind, payload):
    """'stored' 또는 'stale'. payload 에는 정수 version 이 있어야 한다.
    live_summary·agenda_board 는 전체 상태라 version 이 같거나 큰 것만 덮어쓴다.
    agenda_classification 은 바뀐 줄만 오므로 줄 번호별로 합친다 (팀 publisher.merge_classification 과 같은 규칙)."""
    version = payload["version"]
    if kind == "agenda_classification":
        from server.publisher import merge_classification
        with conn.transaction():
            cur = conn.execute("INSERT INTO wherewe_boards (meeting_id, kind, version, payload) VALUES (%s, %s, %s, %s) "
                               "ON CONFLICT DO NOTHING", (meeting_id, kind, version, Jsonb(payload)))
            if cur.rowcount:
                return "stored"
            old = _one(conn, "SELECT version, payload FROM wherewe_boards WHERE meeting_id = %s AND kind = %s FOR UPDATE",
                       (meeting_id, kind))
            if old["version"] > version:
                return "stale"
            merged = merge_classification(old["payload"], payload)
            conn.execute("UPDATE wherewe_boards SET version = %s, payload = %s, updated_at = now() "
                         "WHERE meeting_id = %s AND kind = %s", (merged["version"], Jsonb(merged), meeting_id, kind))
            return "stored"
    cur = conn.execute("INSERT INTO wherewe_boards (meeting_id, kind, version, payload) VALUES (%s, %s, %s, %s) "
                       "ON CONFLICT (meeting_id, kind) DO UPDATE SET version = EXCLUDED.version, payload = EXCLUDED.payload, "
                       "updated_at = now() WHERE wherewe_boards.version <= EXCLUDED.version",
                       (meeting_id, kind, version, Jsonb(payload)))
    return "stored" if cur.rowcount else "stale"


def get_board(conn, meeting_id, kind):
    return _one(conn, "SELECT version, payload, updated_at FROM wherewe_boards WHERE meeting_id = %s AND kind = %s",
                (meeting_id, kind))


def board_versions(conn, meeting_id):
    rows = _all(conn, "SELECT kind, version FROM wherewe_boards WHERE meeting_id = %s", (meeting_id,))
    return {r["kind"]: r["version"] for r in rows}


# ---- 실행 기록 ----
def start_run(conn, kind, meeting_id=None, model=None, started_at=None):
    """started_at: 일을 먼저 하고 기록을 나중에 남기는 쪽(① live_assistant)이 실제 시작 시각을 넘긴다. 없으면 지금."""
    return _one(conn, "INSERT INTO wherewe_agent_runs (kind, meeting_id, model, started_at) VALUES (%s, %s, %s, COALESCE(%s, now())) RETURNING id",
                (kind, meeting_id, model, started_at))["id"]


def log_tool_call(conn, run_id, step, tool, input=None, result=None, error=None):
    conn.execute("INSERT INTO wherewe_tool_calls (run_id, step, tool, input, result, error) VALUES (%s, %s, %s, %s, %s, %s)",
                 (run_id, step, tool, Jsonb(input or {}), Jsonb(result) if result is not None else None, error))


def finish_run(conn, run_id, status, stop_reason, llm_calls=0, tool_calls=0, error=None, input_tokens=None, output_tokens=None):
    conn.execute("UPDATE wherewe_agent_runs SET status = %s, stop_reason = %s, llm_calls = %s, tool_calls = %s, error = %s, "
                 "input_tokens = %s, output_tokens = %s, finished_at = now() WHERE id = %s",
                 (status, stop_reason, llm_calls, tool_calls, error, input_tokens, output_tokens, run_id))


def get_run(conn, run_id):
    run = _one(conn, "SELECT id, kind, meeting_id, status, model, llm_calls, tool_calls, input_tokens, output_tokens, "
                     "stop_reason, error, started_at, finished_at FROM wherewe_agent_runs WHERE id = %s", (run_id,))
    if run is None:
        return None
    run["toolCalls"] = _all(conn, "SELECT step, tool, input, result, error FROM wherewe_tool_calls "
                                  "WHERE run_id = %s ORDER BY step", (run_id,))
    return run


def gap_todos(conn, meeting_id):
    """회의 끝에 찾은 '보드에 없는 할 일' (wherewe/docs/GAP_TODOS.md). 가장 나중 gap_todos 실행의 save_gap_todos 결과.
    status: none(실행 없음) | running | done | failed. todos: [{task, owner, due, evidenceSeqs}]"""
    run = _one(conn, "SELECT id, status FROM wherewe_agent_runs WHERE meeting_id = %s AND kind = 'gap_todos' ORDER BY id DESC LIMIT 1",
               (meeting_id,))
    if run is None:
        return {"status": "none", "runId": None, "todos": []}
    saved = _one(conn, "SELECT result FROM wherewe_tool_calls WHERE run_id = %s AND tool = 'save_gap_todos' ORDER BY step DESC LIMIT 1",
                 (run["id"],))
    todos = [{k: t.get(k) for k in ("task", "owner", "due", "evidenceSeqs")} for t in ((saved or {}).get("result") or {}).get("todos") or []]
    # 찾기는 팀 마지막 보드보다 먼저 돌 수 있다(팀 마무리가 기다림 상한을 넘긴 긴 회의, 실제 회의 기록 12-15).
    # 읽을 때 지금 보드의 할 일과 근거 줄이 겹치는 것을 다시 뺀다 (찾을 때와 같은 규칙, gap_todos.check)
    b = get_board(conn, meeting_id, "agenda_board")
    board_ev = [set(t.get("evidenceSeqs") or []) for a in ((b or {}).get("payload") or {}).get("agendas") or [] for t in a.get("todos") or []]
    late = [t for t in todos if any(set(t.get("evidenceSeqs") or []) & ev for ev in board_ev)]
    todos = [t for t in todos if t not in late]
    return {"status": run["status"], "runId": run["id"], "todos": todos if run["status"] == "done" else [],
            **({"droppedLate": len(late)} if late and run["status"] == "done" else {})}


# ---- 회의 준비 조사 (docs/PREP_AGENT.md) ----
PREP_STUCK = "10 minutes"      # 이보다 오래 running 이면 서버가 다시 켜져 끊긴 것으로 본다


_HELD = ("(w.status = 'ended' OR EXISTS (SELECT 1 FROM wherewe_minutes n WHERE n.meeting_id = w.id)) "
         "AND EXISTS (SELECT 1 FROM wherewe_utterances u WHERE u.meeting_id = w.id)")


def series_minutes(conn, series, workspace_id=1, talk=False):
    """그 모임에서 회의록 문서가 이어진 회의 전부 (회의 순서대로, earlier_minutes 와 같은 모양). 아직 안 만든 회의를 준비할 때 쓴다.
    talk=True 면 끝났지만 아직 확정·색인하지 않은 회의도 넣는다 (docId 는 null, 발언만 읽을 수 있다)."""
    return _all(conn, "SELECT w.id, w.title, w.meeting_date AS \"meetingDate\", w.minutes_doc_id AS \"docId\" FROM wherewe_meetings w "
                      f"WHERE w.workspace_id = %s AND w.series = %s AND (w.minutes_doc_id IS NOT NULL{f' OR ({_HELD})' if talk else ''}) "
                      "ORDER BY w.meeting_date NULLS LAST, w.id", (workspace_id, series))


def series_chars(conn, series, workspace_id=1):
    """그 모임 회의들의 발언 글자 수 합 (한 번에 다 읽힐 수 있는 크기인지 볼 때)"""
    return _one(conn, "SELECT COALESCE(sum(length(u.text)), 0)::int AS n FROM wherewe_utterances u JOIN wherewe_meetings w ON w.id = u.meeting_id "
                      "WHERE w.workspace_id = %s AND w.series = %s", (workspace_id, series))["n"]


def series_done_todos(conn, series, workspace_id=1):
    """그 모임의 회의 준비에서 사람이 [끝남]으로 고른 할 일 글 전부"""
    rows = _all(conn, "SELECT carry_over->'done' AS done FROM wherewe_meetings WHERE workspace_id = %s AND series = %s "
                      "AND jsonb_typeof(carry_over->'done') = 'array'", (workspace_id, series))
    return [t for r in rows for t in r["done"] if isinstance(t, str)]


def start_prep(conn, kind, series, model=None):
    """(실행 번호, 새로 시작했는지). 같은 모임을 이미 조사 중이면 그 실행을 돌려준다 (두 사람이 같이 눌러도 한 번만)."""
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('wherewe-prep'), hashtext(%s))", (series,))
        now = _one(conn, "SELECT id FROM wherewe_agent_runs WHERE series = %s AND status = 'running' "
                         f"AND started_at > now() - interval '{PREP_STUCK}' ORDER BY id DESC LIMIT 1", (series,))
        if now:
            return now["id"], False
        return _one(conn, "INSERT INTO wherewe_agent_runs (kind, series, model) VALUES (%s, %s, %s) RETURNING id", (kind, series, model))["id"], True


def latest_prep(conn, series, workspace_id=1):
    """그 모임을 마지막으로 조사한 결과. status: none | running | done | failed.
    running 이면 progress {done, total}, done 이면 결과(items·agendas·left)와 stale(그 뒤에 회의록이 더 생겼는지)."""
    run = _one(conn, "SELECT id, kind, status, llm_calls AS \"llmCalls\", finished_at AS \"finishedAt\", "
                     f"started_at < now() - interval '{PREP_STUCK}' AS old FROM wherewe_agent_runs WHERE series = %s ORDER BY id DESC LIMIT 1", (series,))
    if run is None:
        return {"status": "none", "runId": None}
    status = "failed" if run["status"] == "running" and run["old"] else run["status"]
    out = {"status": status, "runId": run["id"], "mode": run["kind"].split("_", 1)[1], "llmCalls": run["llmCalls"], "finishedAt": run["finishedAt"]}
    if status == "running":
        p = _one(conn, "SELECT (SELECT (result->>'look')::int FROM wherewe_tool_calls WHERE run_id = %s AND tool = 'list_items') AS total, "
                       "(SELECT count(DISTINCT input->>'item') FROM wherewe_tool_calls WHERE run_id = %s AND tool = 'conclude' AND error IS NULL) AS done",
                 (run["id"], run["id"]))
        out["progress"] = {"done": p["done"], "total": p["total"]}
    if status == "done":
        saved = _one(conn, "SELECT result FROM wherewe_tool_calls WHERE run_id = %s AND tool = 'save_prep' ORDER BY step DESC LIMIT 1", (run["id"],))
        out.update((saved or {}).get("result") or {"items": [], "agendas": [], "left": 0, "meetings": []})
        now = series_minutes(conn, series, workspace_id, talk=out["mode"] == "all")      # 회의가 늘었거나, 초안이던 회의록이 확정돼 색인됐으면 stale
        out["stale"] = [(m["id"], m.get("docId")) for m in out["meetings"]] != [(m["id"], m["docId"]) for m in now]
    return out


# ---- 회의 비서 (docs/ASSISTANT_AGENT.md) ----
def desk_meetings(conn, workspace_id=1, limit=200):
    """비서가 볼 회의 전부 (날짜 순). 회의록이 있으면 doc 과 상태도."""
    return _all(conn, "SELECT * FROM (SELECT w.id, w.title, COALESCE(w.series, '') AS series, COALESCE(w.meeting_date, w.created_at::date) AS date, "
                      "w.status, w.planned, w.agendas, n.status AS minutes_status, n.doc FROM wherewe_meetings w "
                      "LEFT JOIN wherewe_minutes n ON n.meeting_id = w.id WHERE w.workspace_id = %s ORDER BY date DESC, w.id DESC LIMIT %s) x "
                      "ORDER BY date, id", (workspace_id, limit))


def start_secretary(conn, request, model=None):
    """실행 번호. 이미 하고 있는 부탁이 있으면 None (한 번에 하나: 두 번 눌러 비용이 두 번 드는 것을 막는다)."""
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(hashtext('wherewe-secretary'))")
        if _one(conn, f"SELECT 1 AS ok FROM wherewe_agent_runs WHERE kind = 'secretary' AND status = 'running' AND started_at > now() - interval '{PREP_STUCK}' LIMIT 1"):
            return None
        run_id = start_run(conn, "secretary", None, model)
        log_tool_call(conn, run_id, 1, "request", {"text": request})
        return run_id


def secretary_run(conn, run_id, lock=False):
    """비서 실행 하나: {runId, status, request, steps, final, changes, applied, llmCalls}. 비서 실행이 아니면 None."""
    run = _one(conn, "SELECT id, status, stop_reason, llm_calls, input_tokens, output_tokens, "
                     f"started_at < now() - interval '{PREP_STUCK}' AS old FROM wherewe_agent_runs WHERE id = %s AND kind = 'secretary'"
                     + (" FOR UPDATE" if lock else ""), (run_id,))
    if run is None:
        return None
    calls = _all(conn, "SELECT step, tool, input, result, error FROM wherewe_tool_calls WHERE run_id = %s ORDER BY step", (run_id,))
    pick = lambda tool: [c for c in calls if c["tool"] == tool]
    saved, applied = (pick("save_proposal") or [{"result": {}}])[-1]["result"] or {}, {}
    for c in pick("apply"):
        applied.update(c["result"] or {})
    return {"runId": run["id"], "status": "failed" if run["status"] == "running" and run["old"] else run["status"], "stop": run["stop_reason"],
            "request": (pick("request") or [{"input": {}}])[0]["input"].get("text", ""), "final": saved.get("final"), "changes": saved.get("changes") or [],
            "meetings": saved.get("meetings") or {}, "applied": applied, "llmCalls": run["llm_calls"],
            "steps": [c for c in calls if c["tool"] not in ("request", "save_proposal", "apply")]}


def last_step(conn, run_id):
    return _one(conn, "SELECT COALESCE(max(step), 0) AS n FROM wherewe_tool_calls WHERE run_id = %s", (run_id,))["n"]


def add_plan_agenda(conn, meeting_id, agenda):
    """미리 만들어 둔 회의에 안건 하나 {"id", "title"}. 이미 시작했거나 없으면 False."""
    return bool(conn.execute("UPDATE wherewe_meetings SET agendas = agendas || %s WHERE id = %s AND planned", (Jsonb([agenda]), meeting_id)).rowcount)


def same_day_meeting(conn, series, day, workspace_id=1):
    return _one(conn, "SELECT id FROM wherewe_meetings WHERE workspace_id = %s AND series = %s AND meeting_date = %s LIMIT 1", (workspace_id, series, day))


# ---- ① 알림·보류, ② 확인 목록 ----
def add_alert(conn, meeting_id, run_id, a):
    """a 는 tools.emit_alert 가 쌓는 모양 (kind, text, evidenceSeqs, reason, itemId, pastRef, missing, atSeq)."""
    return _one(conn, "INSERT INTO wherewe_alerts (meeting_id, run_id, kind, text, evidence_seqs, reason, item_id, past_ref, "
                      "missing, at_seq) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (meeting_id, run_id, a["kind"], a["text"], list(a["evidenceSeqs"]), a["reason"], a.get("itemId"),
                 a.get("pastRef"), a.get("missing"), a.get("atSeq")))["id"]


QUIET_AFTER = 2      # 한 회의에서 진행자가 같은 종류 알림 이만큼에 [도움 안 됨]을 누르면, 그 뒤 그 종류는 회의 중 카드로 안 띄움 (docs/ALERT_FEEDBACK.md)


def list_alerts(conn, meeting_id):
    """notHelpful: [도움 안 됨]을 누른 사람 수 (0010). notHelpfulHost: 그중 진행자.
    quiet: 이 알림이 생기기 전에 진행자가 같은 종류 알림 QUIET_AFTER 개에 [도움 안 됨]을 눌렀음 → 회의 중 카드로 안 띄우고 확인 목록으로만.
    누른 시각과 알림이 생긴 시각으로 읽을 때 정하므로, 이미 떠 있던 알림은 바뀌지 않는다."""
    return _all(conn, "SELECT a.id, a.run_id AS \"runId\", a.kind, a.text, a.evidence_seqs AS \"evidenceSeqs\", a.reason, "
                      "a.item_id AS \"itemId\", a.past_ref AS \"pastRef\", a.missing, a.at_seq AS \"atSeq\", a.created_at AS \"createdAt\", "
                      "(SELECT count(*) FROM wherewe_alert_feedback f WHERE f.alert_id = a.id)::int AS \"notHelpful\", "
                      "(SELECT count(*) FROM wherewe_alert_feedback f WHERE f.alert_id = a.id AND f.role = 'host')::int AS \"notHelpfulHost\", "
                      "(SELECT count(DISTINCT f.alert_id) FROM wherewe_alert_feedback f JOIN wherewe_alerts b ON b.id = f.alert_id "
                      " WHERE b.meeting_id = a.meeting_id AND b.kind = a.kind AND b.id <> a.id AND f.role = 'host' "
                      " AND f.created_at < a.created_at) >= %s AS quiet "
                      "FROM wherewe_alerts a WHERE a.meeting_id = %s ORDER BY a.id", (QUIET_AFTER, meeting_id))


def add_alert_feedback(conn, meeting_id, alert_id, role, viewer):
    """① 알림에 [도움 안 됨]을 누른 기록. 그 회의의 알림이 아니면 None. 같은 viewer 가 다시 누르면 그대로 둔다.
    돌려주는 값은 그 알림의 지금 notHelpful 수."""
    if _one(conn, "SELECT 1 AS ok FROM wherewe_alerts WHERE id = %s AND meeting_id = %s", (alert_id, meeting_id)) is None:
        return None
    conn.execute("INSERT INTO wherewe_alert_feedback (alert_id, role, viewer) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING",
                 (alert_id, role, viewer))
    return _one(conn, "SELECT count(*)::int AS n FROM wherewe_alert_feedback WHERE alert_id = %s", (alert_id,))["n"]


def add_recheck(conn, meeting_id, run_id, r):
    """r: tools.schedule_recheck 이 쌓는 모양 (itemId, afterSeq, reason, createdAtSeq). 같은 항목은 한 번만."""
    cur = conn.execute("INSERT INTO wherewe_rechecks (meeting_id, run_id, item_id, after_seq, reason, created_at_seq) "
                       "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                       (meeting_id, run_id, r["itemId"], r["afterSeq"], r["reason"], r.get("createdAtSeq")))
    return bool(cur.rowcount)


def list_rechecks(conn, meeting_id):
    return _all(conn, "SELECT id, run_id AS \"runId\", item_id AS \"itemId\", after_seq AS \"afterSeq\", reason, "
                      "created_at_seq AS \"createdAtSeq\" FROM wherewe_rechecks WHERE meeting_id = %s ORDER BY id", (meeting_id,))


def item_type_of(key):
    """agents/agent1 의 후보 이름(todo@3, dp@12, scan@40)에서 종류를 읽는다."""
    head = str(key).split("@", 1)[0].split(":", 1)[0]
    return {"todo": "todo", "dp": "decision", "scan": "scan"}.get(head, "other")


def add_decision(conn, meeting_id, run_id, d):
    """d: agents/agent1 의 log 한 줄 (key, decision, reason, atSeq, final, toolCalls, modelError, raw) + itemText.
    raw 는 그 판단의 마지막 모델 답 원문 (앞 4000자, 모델을 안 불렀으면 None)."""
    decision = d.get("decision") if d.get("decision") in ("알림", "보류", "안 함") else "안 함"
    raw = d.get("raw")
    row = _one(conn, "INSERT INTO wherewe_assistant_decisions (meeting_id, run_id, item_key, item_type, item_text, decision, reason, "
                     "at_seq, final, tool_calls, model_error, raw) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
               (meeting_id, run_id, str(d.get("key") or ""), item_type_of(d.get("key")), d.get("itemText"), decision,
                str(d.get("reason") or ""), d.get("atSeq"), bool(d.get("final")), int(d.get("toolCalls") or 0),
                bool(d.get("modelError")), str(raw)[:4000] if raw is not None else None))
    return row["id"]


def list_decisions(conn, meeting_id):
    return _all(conn, "SELECT id, run_id AS \"runId\", item_key AS \"itemKey\", item_type AS \"itemType\", item_text AS \"itemText\", "
                      "decision, reason, at_seq AS \"atSeq\", final, tool_calls AS \"toolCalls\", model_error AS \"modelError\", "
                      "raw, created_at AS \"createdAt\" FROM wherewe_assistant_decisions WHERE meeting_id = %s ORDER BY id", (meeting_id,))


def list_runs(conn, meeting_id):
    """회의의 실행 기록 요약 (도구 호출 내용은 get_run 으로 따로 읽는다)."""
    return _all(conn, "SELECT id, kind, status, model, llm_calls AS \"llmCalls\", tool_calls AS \"toolCalls\", "
                      "input_tokens AS \"inputTokens\", output_tokens AS \"outputTokens\", stop_reason AS \"stopReason\", error, "
                      "started_at AS \"startedAt\", finished_at AS \"finishedAt\" FROM wherewe_agent_runs WHERE meeting_id = %s ORDER BY id",
                (meeting_id,))


def assistant_record(conn, meeting_id):
    """② 에 넘길 ① 의 기록 (agents/agent2.review 의 a1 모양: alerts, held). 믿을 수 없으면 a1 은 None.
    진행자가 [도움 안 됨]을 누른 알림은 빼고 그 수를 notHelpfulDropped 로, 회의 중 카드로 안 띄운 알림 수를 quiet 로 돌려준다.
    ① 이 회의를 끝까지 깨끗이 마쳤을 때만 넘긴다: 마무리 표시(end_of_meeting)가 있고, 모델 오류도 실패한 실행도 없어야 한다.
    ① 은 '안 함'으로 거른 후보를 DB 에 남기지 않으므로, ① 이 중간에 멈췄다면 ② 는 빈 담당·기한을 전부 다시 본다.
    시험용 가짜 ① (stop_reason 'fake') 의 실행과 알림은 보지 않는다."""
    runs = _all(conn, "SELECT id, status FROM wherewe_agent_runs WHERE meeting_id = %s AND kind IN ('assistant_fixed', 'assistant_agent') "
                      "AND stop_reason IS DISTINCT FROM 'fake'", (meeting_id,))
    if not runs:
        return {"a1": None, "why": "no_assistant"}
    end = _one(conn, "SELECT c.result, c.error FROM wherewe_tool_calls c JOIN wherewe_agent_runs r ON r.id = c.run_id "
                     "WHERE r.meeting_id = %s AND c.tool = 'end_of_meeting' ORDER BY c.id DESC LIMIT 1", (meeting_id,))
    if not end:
        return {"a1": None, "why": "not_finished"}
    if end["error"] or (end["result"] or {}).get("modelErrors") or any(r["status"] == "failed" for r in runs):
        return {"a1": None, "why": "assistant_errors"}
    real = {r["id"] for r in runs}
    mine = [a for a in list_alerts(conn, meeting_id) if a["runId"] in real]
    alerts = [{"kind": a["kind"], "text": a["text"], "reason": a["reason"], "evidenceSeqs": list(a["evidenceSeqs"]),
               "itemId": a["itemId"], "missing": a["missing"]}
              for a in mine if not a["notHelpfulHost"]]          # 진행자가 [도움 안 됨]을 누른 알림은 확인 목록에 다시 올리지 않는다 (ALERT_FEEDBACK.md)
    return {"a1": {"alerts": alerts, "held": list(end["result"].get("held") or [])}, "why": "used",
            "notHelpfulDropped": len(mine) - len(alerts), "quiet": sum(1 for a in mine if a["quiet"] and not a["notHelpfulHost"])}


def replace_review(conn, meeting_id, run_id, items):
    """확인 목록은 덮어쓴다 (save_review_list 와 같음). 이번 실행의 목록만 남긴다."""
    with conn.transaction():
        conn.execute("DELETE FROM wherewe_review_items WHERE meeting_id = %s", (meeting_id,))
        for it in items:
            conn.execute("INSERT INTO wherewe_review_items (meeting_id, run_id, kind, target, why, evidence_seqs) "
                         "VALUES (%s, %s, %s, %s, %s, %s)",
                         (meeting_id, run_id, it.get("kind", ""), it["target"], it["why"], list(it.get("evidenceSeqs") or [])))


def list_review(conn, meeting_id):
    return _all(conn, "SELECT id, run_id AS \"runId\", kind, target, why, evidence_seqs AS \"evidenceSeqs\", checked, resolution "
                      "FROM wherewe_review_items WHERE meeting_id = %s ORDER BY id", (meeting_id,))


def check_review(conn, meeting_id, item_id, checked, resolution=None):
    """확인 목록 한 줄에 사람이 확인했다는 표시를 한다 (끄면 resolution 도 지운다). 없는 항목이면 None."""
    return _one(conn, "UPDATE wherewe_review_items SET checked = %s, resolution = %s, checked_at = CASE WHEN %s THEN now() END "
                      "WHERE meeting_id = %s AND id = %s RETURNING id, kind, target, why, evidence_seqs AS \"evidenceSeqs\", checked, resolution",
                (checked, resolution if checked else None, checked, meeting_id, item_id))


# ---- 세 칸 답변 ----
def add_answer(conn, question, result, meeting_id=None, run_id=None, workspace_id=1):
    """result: answer3 가 돌려주는 모양 (status, meeting, past, general, notes, errorCode)."""
    j = lambda v: Jsonb(v) if v is not None else None
    return _one(conn, "INSERT INTO wherewe_answers (workspace_id, meeting_id, run_id, question, status, meeting_box, past_box, "
                      "general_box, notes, error_code) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (workspace_id, meeting_id, run_id, question, result["status"], j(result.get("meeting")), j(result.get("past")),
                 j(result.get("general")), Jsonb(result.get("notes") or []), result.get("errorCode")))["id"]


def get_answer(conn, answer_id):
    return _one(conn, "SELECT id, workspace_id AS \"workspaceId\", meeting_id AS \"meetingId\", run_id AS \"runId\", question, status, "
                      "meeting_box AS meeting, past_box AS past, general_box AS general, notes, error_code AS \"errorCode\", "
                      "created_at AS \"createdAt\" FROM wherewe_answers WHERE id = %s", (answer_id,))
