"""WhereWe API.

1) 팀 AI 서버가 결과를 PUT 하는 곳 (백엔드 역할). 경로는 팀 publisher.py 의 기본값과 같다.
     PUT /internal/meetings/{id}/live-summary | agenda-classification | agenda-board
   .env 의 BACKEND_BASE_URL 을 이 서버 주소로 두면 팀 서버가 만든 결과가 DB 에 쌓인다.
2) WhereWe 화면이 쓰는 곳: 회의·발언·보드 읽기, 회의록 읽기·저장, ① 돌리기·알림 읽기, ② 돌리기·확인 목록 읽기, 질문하기, 실행 기록.
   ①②·질문은 slots.FakeAI(시험용 가짜)가 답한다. 진짜는 make_router(ai=...) 로 바꿔 끼운다.

오류 형식은 팀 서버와 같다: {"error": "INVALID_INPUT" | "NOT_FOUND" | "NOT_READY" | "NO_UTTERANCES", "detail": "..."}
회의록 저장만 409 를 두 가지 더 쓴다: VERSION_CONFLICT(그사이 다른 곳에서 고침), MINUTES_CONFIRMED(이미 확정). 이때 "current" 에 서버 쪽 회의록을 같이 준다.
로그에는 회의 번호·종류·결과만 남기고 발언 내용은 남기지 않는다.
"""
import datetime
import functools
import logging
import threading
from typing import Any

from fastapi import APIRouter, Body
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from . import secretary, store
from .minutes_rag import CALLBACK_PATH, meeting_of
from .slots import FakeAI, NoUtterances

log = logging.getLogger("wherewe.api")

MAX_TITLE = 300
MAX_QUESTION = 2000
MAX_REQUEST = 500
MAX_LINES = 2000
MAX_AGENDAS = 50
MAX_SECTIONS = 50
MAX_ITEMS = 300          # 한 절의 줄 수
MAX_ITEM_TEXT = 5000
PUT_KINDS = {"live-summary": "live_summary", "agenda-classification": "agenda_classification", "agenda-board": "agenda_board"}


class InvalidInput(ValueError):
    pass


def err(status, error, detail):
    return JSONResponse(status_code=status, content={"error": error, "detail": detail})


def invalid(detail):
    return err(400, "INVALID_INPUT", detail)


def not_found(detail):
    return err(404, "NOT_FOUND", detail)


def path_id(value, name="id"):
    if not (value.isascii() and value.isdigit()) or int(value) <= 0 or int(value) > 2**62:
        raise InvalidInput(f"{name} 는 양의 정수여야 함")
    return int(value)


def need_dict(body):
    if not isinstance(body, dict):
        raise InvalidInput("본문이 JSON 객체가 아님")
    return body


def text_field(body, key, limit, required=True):
    v = body.get(key)
    if v is None and not required:
        return None
    if not isinstance(v, str) or not v.strip():
        raise InvalidInput(f"{key} 는 비어 있지 않은 글이어야 함")
    if len(v) > limit:
        raise InvalidInput(f"{key} 는 {limit}자 이하여야 함")
    return v.strip()


def int_field(body, key, required=True, minimum=1):
    v = body.get(key)
    if v is None and not required:
        return None
    if isinstance(v, bool) or not isinstance(v, int) or v < minimum:
        raise InvalidInput(f"{key} 는 {minimum} 이상의 정수여야 함")
    return v


def parse_lines(body):
    lines = body.get("lines")
    if not isinstance(lines, list) or not lines:
        raise InvalidInput("lines 는 비어 있지 않은 목록이어야 함")
    if len(lines) > MAX_LINES:
        raise InvalidInput(f"lines 는 한 번에 {MAX_LINES}개 이하여야 함")
    out = []
    for i, ln in enumerate(lines):
        if not isinstance(ln, dict):
            raise InvalidInput(f"lines[{i}] 가 객체가 아님")
        try:
            out.append({"seq": int_field(ln, "seq"), "text": text_field(ln, "text", 10000),
                        "speaker": text_field(ln, "speaker", 100, required=False),
                        "startMs": int_field(ln, "startMs", required=False, minimum=0),
                        "endMs": int_field(ln, "endMs", required=False, minimum=0)})
        except InvalidInput as e:
            raise InvalidInput(f"lines[{i}].{e}")
    return out


def parse_agendas(body):
    """화면이 회의를 만들 때 정한 안건 [{"id", "title"}]. 없으면 빈 목록."""
    v = body.get("agendas")
    if v is None:
        return []
    if not isinstance(v, list) or len(v) > MAX_AGENDAS:
        raise InvalidInput(f"agendas 는 {MAX_AGENDAS}개 이하의 목록이어야 함")
    out = []
    for i, a in enumerate(v):
        if not isinstance(a, dict):
            raise InvalidInput(f"agendas[{i}] 가 객체가 아님")
        try:
            out.append({"id": text_field(a, "id", 50), "title": text_field(a, "title", MAX_TITLE)})
        except InvalidInput as e:
            raise InvalidInput(f"agendas[{i}].{e}")
    return out


def parse_carry_over(body):
    """회의 준비에서 고른 앞 회의 할 일: {"meetingId": 앞 회의 id, "done": [끝남으로 고른 할 일 글]}. 없으면 None."""
    v = body.get("carryOver")
    if v is None:
        return None
    if not isinstance(v, dict):
        raise InvalidInput("carryOver 는 객체여야 함")
    mid = int_field(v, "meetingId")
    done = v.get("done") if v.get("done") is not None else []
    if not isinstance(done, list) or len(done) > 200 or not all(isinstance(x, str) and 0 < len(x) <= 500 for x in done):
        raise InvalidInput("carryOver.done 은 할 일 글(1~500자) 목록이어야 함 (200개까지)")
    return {"meetingId": mid, "done": done}


def _opt_text(d, key, limit):
    v = d.get(key)
    if v is None:
        return None
    if not isinstance(v, str) or len(v) > limit:
        raise InvalidInput(f"{key} 는 {limit}자 이하의 글이어야 함")
    return v


def parse_doc(v):
    """화면의 회의록 MinutesSection[] 모양만 받는다. 모르는 칸은 버린다.
    줄의 text 는 비어 있어도 된다 (사람이 채울 빈칸)."""
    if not isinstance(v, list) or len(v) > MAX_SECTIONS:
        raise InvalidInput(f"doc 은 {MAX_SECTIONS}개 이하의 절 목록이어야 함")
    out = []
    for i, sec in enumerate(v):
        if not isinstance(sec, dict) or not isinstance(sec.get("items"), list) or len(sec["items"]) > MAX_ITEMS:
            raise InvalidInput(f"doc[{i}] 은 title 과 {MAX_ITEMS}개 이하의 items 가 있는 객체여야 함")
        try:
            title = text_field(sec, "title", MAX_TITLE)
        except InvalidInput as e:
            raise InvalidInput(f"doc[{i}].{e}")
        items = []
        for j, it in enumerate(sec["items"]):
            where = f"doc[{i}].items[{j}]"
            if not isinstance(it, dict):
                raise InvalidInput(f"{where} 가 객체가 아님")
            cites = it.get("cites", [])
            if not isinstance(cites, list) or len(cites) > 200 or any(isinstance(c, bool) or not isinstance(c, int) or c < 1 for c in cites):
                raise InvalidInput(f"{where}.cites 는 1 이상 정수 목록이어야 함")
            try:
                row = {"id": text_field(it, "id", 100), "text": _opt_text(it, "text", MAX_ITEM_TEXT) or "", "cites": cites}
                for key, limit in (("label", 200), ("owner", 100), ("due", 100)):
                    if key in it:
                        row[key] = _opt_text(it, key, limit)
            except InvalidInput as e:
                raise InvalidInput(f"{where}.{e}")
            for key in ("manual", "isTodo"):
                if key in it:
                    if not isinstance(it[key], bool):
                        raise InvalidInput(f"{where}.{key} 는 true/false 여야 함")
                    row[key] = it[key]
            items.append(row)
        out.append({"title": title, "items": items})
    return out


def make_router(pool, ai=None, on_board=None, on_confirm=None, on_utterances=None):
    """pool: .connection() 이 있는 연결 풀 (db.LazyPool 또는 psycopg_pool.ConnectionPool). ai: slots.FakeAI 같은 객체.
    on_board(meeting_id): 안건 보드가 새로 저장될 때 부른다 (① 자동 동작). 실패해도 PUT 응답에는 영향이 없다.
    on_utterances(meeting_id, seqs): 발언을 받았을 때 부른다 (① 새 발언 읽기의 기다림 상한, docs/LIVE_SCAN_WAIT.md). 실패해도 응답은 그대로.
    on_confirm(conn, meeting_id): 회의록을 확정했을 때 부른다 (minutes_rag.MinutesIndexer: 팀 RAG 에 넣기).
    실패해도 회의록 저장은 그대로다. 없으면 확정해도 RAG 에 넣지 않는다."""
    from psycopg import OperationalError
    from psycopg.errors import UndefinedColumn, UndefinedTable
    from psycopg_pool import PoolTimeout

    ai = ai or FakeAI()
    db_down = (OperationalError, PoolTimeout)
    router = APIRouter()

    def guarded(fn):
        """DB 를 쓸 수 없거나 마이그레이션을 안 했으면 503, 형식 오류는 400 으로 바꾼다."""
        @functools.wraps(fn)                  # FastAPI 가 원래 함수의 인자(경로·본문)를 읽을 수 있게
        def run(*a, **kw):
            try:
                return fn(*a, **kw)
            except InvalidInput as e:
                return invalid(str(e))
            except db_down as e:
                log.error("DB 오류 error=%s", type(e).__name__)
                return err(503, "NOT_READY", "DB 를 쓸 수 없음")
            except (UndefinedTable, UndefinedColumn):          # 새 마이그레이션(예: 0006)을 안 했을 때
                log.error("표 없음: python -m wherewe.db.migrate 필요")
                return err(503, "NOT_READY", "표 없음 (마이그레이션 필요)")
        return run

    def meeting_or_none(conn, meeting_id):
        return store.get_meeting(conn, meeting_id)

    # ---------- 1) 팀 AI 서버가 PUT 하는 결과 ----------
    for suffix, kind in PUT_KINDS.items():
        def make(kind):
            @guarded
            def put_result(meeting_id: str, body: Any = Body(...)):
                mid = path_id(meeting_id, "meetingId")
                body = need_dict(body)
                if isinstance(body.get("version"), bool) or not isinstance(body.get("version"), int):
                    raise InvalidInput("version 은 정수여야 함")
                with pool.connection() as conn:
                    if meeting_or_none(conn, mid) is None:
                        return not_found("알 수 없는 회의")
                    result = store.save_board(conn, mid, kind, body)
                log.info("결과 수신 meeting=%s kind=%s version=%s result=%s", mid, kind, body["version"], result)
                if on_board is not None and kind == "agenda_board" and result == "stored":
                    try:
                        on_board(mid)
                    except Exception as e:
                        log.error("보드 후속 처리 호출 실패 meeting=%s error=%s", mid, type(e).__name__)
                return {"accepted": True, "result": result}
            return put_result
        router.add_api_route(f"/internal/meetings/{{meeting_id}}/{suffix}", make(kind), methods=["PUT"],
                             name=f"put_{kind}", tags=["팀 AI 서버 결과 받기"])

    # ---------- 2) WhereWe 화면용 ----------
    @router.post("/wherewe/meetings", status_code=201, tags=["회의"])
    @guarded
    def create_meeting(body: Any = Body(...)):
        body = need_dict(body)
        title = text_field(body, "title", MAX_TITLE)
        series = text_field(body, "series", 100, required=False)
        host = text_field(body, "host", 100, required=False)
        agendas = parse_agendas(body)
        carry_over = parse_carry_over(body)
        date = None
        if body.get("meetingDate") is not None:
            try:
                date = datetime.date.fromisoformat(str(body["meetingDate"]))
            except ValueError:
                raise InvalidInput("meetingDate 는 YYYY-MM-DD 형식이어야 함")
        with pool.connection() as conn:
            m = store.create_meeting(conn, title, series, date, host=host, agendas=agendas, carry_over=carry_over)
        log.info("회의 만들기 meeting=%s", m["id"])
        return m

    @router.get("/wherewe/previous-todos", tags=["회의"])
    @guarded
    def get_previous_todos(series: str = ""):
        """회의 준비(A4)에서 보여 줄 앞 회의 할 일: 그 모임의 가장 나중 회의 (확정 회의록이 있으면 회의록, 없으면 마지막 보드)."""
        series = series.strip()
        if not series or len(series) > 100:
            raise InvalidInput("series 가 필요함 (100자까지)")
        with pool.connection() as conn:
            prev = store.latest_series_todos(conn, series)
        return prev or {"meetingId": None, "title": None, "source": None, "todos": []}

    def series_name(v):
        v = v.strip() if isinstance(v, str) else ""
        if not v or len(v) > 100:
            raise InvalidInput("series 가 필요함 (100자까지)")
        return v

    @router.post("/wherewe/prep/run", tags=["회의 준비 조사"], status_code=202)
    @guarded
    def run_prep(body: Any = Body(...)):
        """그 모임의 지난 할 일·미룬 주제가 지금 어떻게 됐는지 조사를 시작한다 (docs/PREP_AGENT.md). 몇 분 걸릴 수 있어 바로 돌아온다.
        진행과 결과는 GET /wherewe/prep?series= 로 읽는다. 이미 조사 중이면 새로 시작하지 않는다."""
        series, today = series_name(need_dict(body).get("series")), datetime.date.today()
        with pool.connection() as conn:
            run_id, fresh = store.start_prep(conn, ai.prep_kind, series, ai.model)

        def work():
            try:
                with pool.connection() as conn:
                    ai.prep(conn, run_id, series, today)
            except Exception as e:                       # DB 가 끊긴 때. 화면은 오래된 running 을 실패로 본다
                log.error("회의 준비 조사 중단 run=%s error=%s", run_id, type(e).__name__)
        if fresh:
            threading.Thread(target=work, name=f"wherewe-prep-{run_id}", daemon=True).start()
        log.info("회의 준비 조사 run=%s 새로=%s", run_id, fresh)
        return {"runId": run_id, "started": fresh}

    @router.get("/wherewe/prep", tags=["회의 준비 조사"])
    @guarded
    def get_prep(series: str = ""):
        """그 모임을 마지막으로 조사한 것. status: none | running(progress) | done(items·agendas·left·stale) | failed.
        항목 상태: 끝남 | 안 끝남 | 바뀜 | 말 없음 | 확인 필요 | 처음 확인. 안건에 넣는 것은 사람이 한다."""
        series = series_name(series)
        with pool.connection() as conn:
            return store.latest_prep(conn, series)

    @router.post("/wherewe/secretary/run", tags=["회의 비서"], status_code=202)
    @guarded
    def run_secretary(body: Any = Body(...)):
        """말로 시킨 일을 시작한다 (docs/ASSISTANT_AGENT.md). 바로 돌아오고, 진행과 제안은 GET /wherewe/secretary/{runId} 로 읽는다.
        제안만 만들고 아무것도 저장하지 않는다. 이미 하고 있는 부탁이 있으면 409 BUSY."""
        text, today = text_field(need_dict(body), "request", MAX_REQUEST), datetime.date.today()
        with pool.connection() as conn:
            run_id = store.start_secretary(conn, text, ai.model)
        if run_id is None:
            return err(409, "BUSY", "앞서 시킨 일을 아직 하고 있음")

        def work():
            try:
                with pool.connection() as conn:
                    ai.secretary(conn, run_id, text, today)
            except Exception as e:                       # DB 가 끊긴 때. 화면은 오래된 running 을 실패로 본다
                log.error("회의 비서 중단 run=%s error=%s", run_id, type(e).__name__)
        threading.Thread(target=work, name=f"wherewe-secretary-{run_id}", daemon=True).start()
        log.info("회의 비서 run=%s", run_id)
        return {"runId": run_id}

    @router.get("/wherewe/secretary/{run_id}", tags=["회의 비서"])
    @guarded
    def get_secretary(run_id: str):
        """비서 실행 하나. status: running(steps 가 늘어난다) | done(final·changes) | failed. applied: 변경마다 저장한 결과."""
        rid = path_id(run_id, "runId")
        with pool.connection() as conn:
            return store.secretary_run(conn, rid) or not_found("알 수 없는 실행")

    @router.post("/wherewe/secretary/{run_id}/apply", tags=["회의 비서"])
    @guarded
    def apply_secretary(run_id: str, body: Any = Body(...)):
        """사람이 고른 제안만 저장한다. 본문 {"accept": ["c1", …]}. 저장 직전에 지금 값을 다시 보고, 그사이 바뀐 것은 덮어쓰지 않는다."""
        rid, accept = path_id(run_id, "runId"), need_dict(body).get("accept")
        if not isinstance(accept, list) or not accept or not all(isinstance(a, str) for a in accept):
            raise InvalidInput("accept 는 비어 있지 않은 변경 id 목록이어야 함")
        with pool.connection() as conn:
            applied = secretary.apply(conn, rid, set(accept))
        if applied is None:
            return not_found("제안이 없는 실행")
        log.info("회의 비서 저장 run=%s 결과=%s", rid, [applied[a]["result"] for a in accept if a in applied])
        return {"applied": applied}

    @router.put("/wherewe/meetings/{meeting_id}/plan", tags=["회의"])
    @guarded
    def put_plan(meeting_id: str, body: Any = Body(...)):
        """미리 만들어 둔 회의(planned)의 이름·모임·안건을 회의 준비 화면에서 고친 값으로 바꾼다. start=true 면 시작한 회의로 바꾼다.
        본문 {title, series?, agendas, carryOver?, start?}. 이미 시작한 회의면 409 STARTED."""
        mid, body = path_id(meeting_id, "meetingId"), need_dict(body)
        args = (text_field(body, "title", MAX_TITLE), text_field(body, "series", 100, required=False), parse_agendas(body), parse_carry_over(body))
        with pool.connection() as conn:
            m = store.update_plan(conn, mid, *args, planned=body.get("start") is not True)
        return m or err(409, "STARTED", "이미 시작했거나 미리 만든 회의가 아님")

    @router.get("/wherewe/meetings", tags=["회의"])
    @guarded
    def list_meetings():
        with pool.connection() as conn:
            return {"meetings": store.list_meetings(conn)}

    @router.get("/wherewe/meetings/{meeting_id}", tags=["회의"])
    @guarded
    def get_meeting(meeting_id: str):
        mid = path_id(meeting_id, "meetingId")
        with pool.connection() as conn:
            m = meeting_or_none(conn, mid)
            if m is None:
                return not_found("알 수 없는 회의")
            return {**m, "boards": store.board_versions(conn, mid)}

    @router.post("/wherewe/meetings/{meeting_id}/utterances", tags=["회의"])
    @guarded
    def post_utterances(meeting_id: str, body: Any = Body(...)):
        mid = path_id(meeting_id, "meetingId")
        lines = parse_lines(need_dict(body))
        with pool.connection() as conn:
            if meeting_or_none(conn, mid) is None:
                return not_found("알 수 없는 회의")
            added = store.add_utterances(conn, mid, lines)
        log.info("발언 저장 meeting=%s 받음=%d 새로=%d", mid, len(lines), added)
        if on_utterances is not None and added:
            try:
                on_utterances(mid, [ln["seq"] for ln in lines])
            except Exception as e:
                log.error("발언 후속 처리 호출 실패 meeting=%s error=%s", mid, type(e).__name__)
        return {"received": len(lines), "added": added}

    @router.get("/wherewe/meetings/{meeting_id}/utterances", tags=["회의"])
    @guarded
    def get_utterances(meeting_id: str, after: int = 0):
        """발언 줄을 줄 번호 순으로 최대 MAX_LINES 개. 더 있으면 마지막 seq 를 after 로 다시 부른다."""
        mid = path_id(meeting_id, "meetingId")
        if after < 0:
            raise InvalidInput("after 는 0 이상이어야 함")
        with pool.connection() as conn:
            if meeting_or_none(conn, mid) is None:
                return not_found("알 수 없는 회의")
            rows = store.utterances(conn, mid, after_seq=after, limit=MAX_LINES + 1)
        return {"utterances": rows[:MAX_LINES], "more": len(rows) > MAX_LINES}

    @router.get("/wherewe/meetings/{meeting_id}/minutes", tags=["회의록"])
    @guarded
    def get_minutes(meeting_id: str):
        mid = path_id(meeting_id, "meetingId")
        with pool.connection() as conn:
            if meeting_or_none(conn, mid) is None:
                return not_found("알 수 없는 회의")
            row = store.get_minutes(conn, mid)
        if row is None:
            return not_found("아직 저장한 회의록이 없음")
        return row

    @router.put("/wherewe/meetings/{meeting_id}/minutes", tags=["회의록"])
    @guarded
    def put_minutes(meeting_id: str, body: Any = Body(...)):
        """회의록 저장. 본문 {doc, status: draft|confirmed, templateName?, baseVersion}.
        baseVersion 은 화면이 마지막으로 읽은(또는 저장한) version, 처음이면 null.
        그사이 다른 곳에서 고쳤으면 409 VERSION_CONFLICT, 이미 확정이면 409 MINUTES_CONFIRMED."""
        mid = path_id(meeting_id, "meetingId")
        body = need_dict(body)
        status = body.get("status")
        if status not in ("draft", "confirmed"):
            raise InvalidInput("status 는 draft 나 confirmed 여야 함")
        if "baseVersion" not in body:
            raise InvalidInput("baseVersion 이 필요함 (처음 저장이면 null)")
        base = int_field(body, "baseVersion", required=False, minimum=0)
        doc = parse_doc(body.get("doc"))
        template = text_field(body, "templateName", 100, required=False)
        with pool.connection() as conn:
            if meeting_or_none(conn, mid) is None:
                return not_found("알 수 없는 회의")
            result, row = store.save_minutes(conn, mid, doc, status, template, base)
            if result == "saved" and status == "confirmed" and on_confirm is not None:
                send_to_rag(conn, mid)
                row = store.get_minutes(conn, mid)
        log.info("회의록 저장 meeting=%s 결과=%s", mid, result)
        if result == "saved":
            return row
        code, detail = (("MINUTES_CONFIRMED", "이미 확정한 회의록은 고칠 수 없음") if result == "confirmed"
                        else ("VERSION_CONFLICT", "그사이 다른 곳에서 회의록을 고쳤음. 다시 읽고 고쳐야 함"))
        return JSONResponse(status_code=409, content={"error": code, "detail": detail, "current": jsonable_encoder(row)})

    def send_to_rag(conn, mid):
        try:
            return on_confirm(conn, mid)
        except Exception as e:                   # 넣기가 실패해도 회의록 저장은 성공으로 둔다
            log.error("확정 회의록 RAG 보내기 실패 meeting=%s error=%s", mid, type(e).__name__)
            store.set_minutes_rag(conn, mid, "not_sent", f"보내기 오류 ({type(e).__name__})")
            return "not_sent"

    @router.post("/wherewe/meetings/{meeting_id}/minutes/rag", tags=["회의록"])
    @guarded
    def resend_minutes_rag(meeting_id: str):
        """확정 회의록을 팀 RAG 에 다시 보낸다 (못 보냈거나 실패했을 때, 이 기능 전에 확정한 회의록)."""
        mid = path_id(meeting_id, "meetingId")
        if on_confirm is None:
            return err(503, "NOT_READY", "RAG 넣기가 꺼져 있음 (RAG_DATABASE_URL 없음)")
        with pool.connection() as conn:
            if meeting_or_none(conn, mid) is None:
                return not_found("알 수 없는 회의")
            mn = store.get_minutes(conn, mid)
            if mn is None or mn["status"] != "confirmed":
                return err(409, "NOT_CONFIRMED", "확정한 회의록만 RAG 에 넣음")
            send_to_rag(conn, mid)
            return store.get_minutes(conn, mid)

    @router.post(CALLBACK_PATH, tags=["팀 AI 서버 결과 받기"])
    @guarded
    def rag_callback(body: Any = Body(...)):
        """팀 RAG 작업자의 처리 결과 콜백 {sourceType, docId, docVersion, status: ready|failed, errorCode, chunkCount}.
        지금 확정본의 version 과 같을 때만 적는다. ready 면 회의와 RAG 문서를 잇는다 (minutes_doc_id)."""
        body = need_dict(body)
        doc_id = int_field(body, "docId")
        mid = meeting_of(doc_id)
        if body.get("sourceType") != "minutes" or mid is None:
            return not_found("WhereWe 가 넣은 회의록 문서가 아님")
        version = str(body.get("docVersion", ""))
        if not (version.isascii() and version.isdigit()):
            raise InvalidInput("docVersion 은 숫자 글이어야 함")
        status = body.get("status")
        if status not in ("ready", "failed"):
            raise InvalidInput("status 는 ready 나 failed 여야 함")
        error = body.get("errorCode") if isinstance(body.get("errorCode"), str) else None
        with pool.connection() as conn:
            applied = store.minutes_rag_result(conn, mid, int(version), status == "ready", doc_id, error)
        log.info("회의록 RAG 결과 meeting=%s version=%s status=%s 적음=%s", mid, version, status, applied)
        return {"accepted": True, "result": "stored" if applied else "stale"}

    @router.get("/wherewe/meetings/{meeting_id}/board", tags=["회의"])
    @guarded
    def get_board(meeting_id: str):
        mid = path_id(meeting_id, "meetingId")
        with pool.connection() as conn:
            if meeting_or_none(conn, mid) is None:
                return not_found("알 수 없는 회의")
            row = store.get_board(conn, mid, "agenda_board")
        if row is None:
            return not_found("아직 받은 안건 보드가 없음")
        return {"version": row["version"], "board": row["payload"], "updatedAt": row["updated_at"]}

    @router.post("/wherewe/meetings/{meeting_id}/assistant/run", tags=["① 회의 중 도우미"])
    @guarded
    def run_assistant(meeting_id: str, body: Any = Body(default=None)):
        mid = path_id(meeting_id, "meetingId")
        mode = "fixed" if body is None else need_dict(body).get("mode", "fixed")
        if mode not in ("agent", "fixed"):
            raise InvalidInput("mode 는 agent 나 fixed 여야 함")
        with pool.connection() as conn:
            if meeting_or_none(conn, mid) is None:
                return not_found("알 수 없는 회의")
            try:
                out = ai.assistant(conn, mid, mode)
            except NoUtterances:
                return err(409, "NO_UTTERANCES", "발언 줄이 아직 없어서 알림을 만들 수 없음")
        log.info("① 실행 meeting=%s mode=%s run=%s", mid, mode, out["runId"])
        return out

    @router.get("/wherewe/meetings/{meeting_id}/alerts", tags=["① 회의 중 도우미"])
    @guarded
    def get_alerts(meeting_id: str):
        mid = path_id(meeting_id, "meetingId")
        with pool.connection() as conn:
            if meeting_or_none(conn, mid) is None:
                return not_found("알 수 없는 회의")
            return {"alerts": store.list_alerts(conn, mid), "rechecks": store.list_rechecks(conn, mid)}

    @router.post("/wherewe/meetings/{meeting_id}/alerts/{alert_id}/not-helpful", tags=["① 회의 중 도우미"])
    @guarded
    def alert_not_helpful(meeting_id: str, alert_id: str, body: Any = Body(...)):
        """① 알림 카드의 [도움 안 됨]. 누른 사실만 남긴다 (이유·글은 받지 않음). 본문 {role: host|guest, viewer}.
        viewer 는 브라우저마다 화면이 만든 임의 문자열이라, 같은 사람이 여러 번 눌러도 한 번으로 센다."""
        mid, aid = path_id(meeting_id, "meetingId"), path_id(alert_id, "alertId")
        body = need_dict(body)
        role = body.get("role")
        if role not in ("host", "guest"):
            raise InvalidInput("role 은 host 나 guest 여야 함")
        viewer = text_field(body, "viewer", 64)
        with pool.connection() as conn:
            n = store.add_alert_feedback(conn, mid, aid, role, viewer)
        if n is None:
            return not_found("이 회의의 알림이 아님")
        log.info("도움 안 됨 meeting=%s alert=%s role=%s", mid, aid, role)
        return {"alertId": aid, "notHelpful": n}

    @router.get("/wherewe/meetings/{meeting_id}/assistant-decisions", tags=["① 회의 중 도우미"])
    @guarded
    def get_assistant_decisions(meeting_id: str):
        """① 이 후보마다 내린 판단(알림 / 보류 / 안 함)과 이유. '안 함'은 여기에만 남는다 (화면 E1)."""
        mid = path_id(meeting_id, "meetingId")
        with pool.connection() as conn:
            if meeting_or_none(conn, mid) is None:
                return not_found("알 수 없는 회의")
            return {"decisions": store.list_decisions(conn, mid)}

    @router.get("/wherewe/meetings/{meeting_id}/runs", tags=["실행 기록"])
    @guarded
    def get_meeting_runs(meeting_id: str):
        """이 회의의 ①·②·질문 실행 기록 요약. 도구 호출 순서는 GET /wherewe/runs/{runId}."""
        mid = path_id(meeting_id, "meetingId")
        with pool.connection() as conn:
            if meeting_or_none(conn, mid) is None:
                return not_found("알 수 없는 회의")
            return {"runs": store.list_runs(conn, mid)}

    @router.get("/wherewe/meetings/{meeting_id}/gap-todos", tags=["회의"])
    @guarded
    def get_gap_todos(meeting_id: str):
        """회의 끝에 AI 가 발언에서 찾은, 안건 보드에 없는 할 일 (wherewe/docs/GAP_TODOS.md). 화면은 회의록 초안을 만들 때 보드 할 일 뒤에 넣는다.
        status: none(켜져 있지 않거나 아직 안 돎) | running | done | failed. done 일 때만 todos 가 찬다."""
        mid = path_id(meeting_id, "meetingId")
        with pool.connection() as conn:
            if meeting_or_none(conn, mid) is None:
                return not_found("알 수 없는 회의")
            return store.gap_todos(conn, mid)

    @router.post("/wherewe/meetings/{meeting_id}/review/run", tags=["② 마무리 확인"])
    @guarded
    def run_review(meeting_id: str):
        mid = path_id(meeting_id, "meetingId")
        with pool.connection() as conn:
            if meeting_or_none(conn, mid) is None:
                return not_found("알 수 없는 회의")
            out = ai.review(conn, mid)
        log.info("② 실행 meeting=%s run=%s", mid, out["runId"])
        return out

    @router.get("/wherewe/meetings/{meeting_id}/review-items", tags=["② 마무리 확인"])
    @guarded
    def get_review_items(meeting_id: str):
        mid = path_id(meeting_id, "meetingId")
        with pool.connection() as conn:
            if meeting_or_none(conn, mid) is None:
                return not_found("알 수 없는 회의")
            return {"items": store.list_review(conn, mid)}

    @router.put("/wherewe/meetings/{meeting_id}/review-items/{item_id}", tags=["② 마무리 확인"])
    @guarded
    def check_review_item(meeting_id: str, item_id: str, body: Any = Body(...)):
        """확인 목록 한 줄을 사람이 확인했다고 표시한다 (A8). resolution 은 고른 버튼 이름 (예: 바뀐 결정이에요). 확정은 하지 않는다."""
        mid = path_id(meeting_id, "meetingId")
        iid = path_id(item_id, "itemId")
        body = need_dict(body)
        if not isinstance(body.get("checked"), bool):
            raise InvalidInput("checked 는 true/false 여야 함")
        resolution = text_field(body, "resolution", 40, required=False)
        with pool.connection() as conn:
            if meeting_or_none(conn, mid) is None:
                return not_found("알 수 없는 회의")
            row = store.check_review(conn, mid, iid, body["checked"], resolution)
        return row if row else not_found("알 수 없는 확인 항목")

    @router.put("/wherewe/meetings/{meeting_id}/minutes-doc", tags=["회의"])
    @guarded
    def set_minutes_doc(meeting_id: str, body: Any = Body(...)):
        """확정 회의록이 들어 있는 팀 RAG 문서(rag_documents.doc_id)를 이 회의에 이어 준다. docId 를 null 로 주면 푼다.
        지난 회의록 검색은 이렇게 이어진, 같은 모임(series)의 앞선 회의만 본다."""
        mid = path_id(meeting_id, "meetingId")
        body = need_dict(body)
        if "docId" not in body:
            raise InvalidInput("docId 가 필요함 (연결을 풀려면 null)")
        doc_id = int_field(body, "docId", required=False)
        with pool.connection() as conn:
            if not store.set_minutes_doc(conn, mid, doc_id):
                return not_found("알 수 없는 회의")
        return {"meetingId": mid, "minutesDocId": doc_id}

    @router.post("/wherewe/ask", tags=["더 물어보기"])
    @guarded
    def ask(body: Any = Body(...)):
        body = need_dict(body)
        question = text_field(body, "question", MAX_QUESTION)
        meeting_id = int_field(body, "meetingId", required=False)
        with pool.connection() as conn:
            if meeting_id is not None and meeting_or_none(conn, meeting_id) is None:
                return not_found("알 수 없는 회의")
            out = ai.ask(conn, question, meeting_id)
        log.info("질문 answer=%s status=%s", out["answerId"], out["status"])
        return out

    @router.get("/wherewe/answers/{answer_id}", tags=["더 물어보기"])
    @guarded
    def get_answer(answer_id: str):
        aid = path_id(answer_id, "answerId")
        with pool.connection() as conn:
            row = store.get_answer(conn, aid)
        return row if row else not_found("알 수 없는 답변")

    @router.get("/wherewe/runs/{run_id}", tags=["실행 기록"])
    @guarded
    def get_run(run_id: str):
        rid = path_id(run_id, "runId")
        with pool.connection() as conn:
            row = store.get_run(conn, rid)
        return row if row else not_found("알 수 없는 실행")

    return router
