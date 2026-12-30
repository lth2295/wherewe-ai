"""WhereWe 서버 진입점.

실행(저장소 루트에서): uvicorn wherewe.api.app:app --reload
팀 서버(server/main.py)를 고치지 않고 그대로 불러와서, 그 앱에 WhereWe 라우터를 얹는다.
  - 팀 쪽 수신 API(/internal/meetings/{id}/batches 등)는 그대로 열린다
  - 팀 서버가 PUT 하는 결과는 BACKEND_BASE_URL 로 나가므로, 이 서버 주소(예: http://127.0.0.1:8000)로 두면 DB 에 쌓인다
DB 주소는 WHEREWE_DATABASE_URL, 없으면 RAG_DATABASE_URL (루트 .env 하나). 처음 한 번 python -m wherewe.db.migrate 가 필요하다.
"""
from server.main import app          # 팀 앱 (요약·안건 보드·RAG·회의록 초안). 저장소 루트가 import 경로에 있어야 한다

import os

from wherewe.db.db import LazyPool
from .routes import make_router

pool = LazyPool()
ask_real = os.environ.get("WHEREWE_ASK") == "real"          # 세 칸 답변을 진짜로
review_real = os.environ.get("WHEREWE_REVIEW") == "real"    # ② 를 진짜로. 켜면 회의가 끝날 때 자동으로 돈다
assistant_real = os.environ.get("WHEREWE_ASSISTANT") == "real"   # ① 을 진짜로. 켜면 보드가 저장될 때마다 자동으로 돈다
assistant_mode = os.environ.get("WHEREWE_ASSISTANT_MODE", "fixed")   # fixed(기본) | agent
if assistant_mode not in ("fixed", "agent"):
    raise RuntimeError("WHEREWE_ASSISTANT_MODE 는 fixed 나 agent 여야 함")
assistant_scan = os.environ.get("WHEREWE_ASSISTANT_SCAN", "1") != "0"   # ① 새 발언 읽기(팀 보드가 빠뜨린 할 일). 기본 켬, 0 이면 끔
ask_mode = os.environ.get("WHEREWE_ASK_MODE", "fixed")      # 세 칸 답변 방식: fixed(기본) | agent(지난 회의록을 여러 번 찾음)
if ask_mode not in ("fixed", "agent"):
    raise RuntimeError("WHEREWE_ASK_MODE 는 fixed 나 agent 여야 함")
past_search = os.environ.get("WHEREWE_PAST_SEARCH", "meeting")   # 세 칸 답변의 지난 회의 검색: meeting(기본, 회의 RAG v6) | team(팀 RAG). 시리즈 F 답변 평가로 바꿈 (docs/SERIES_F_EVAL.md 11-1)
if past_search not in ("team", "meeting"):
    raise RuntimeError("WHEREWE_PAST_SEARCH 는 team 이나 meeting 이어야 함")
gap_real = os.environ.get("WHEREWE_GAP_TODOS") == "real"   # 회의 끝에 보드에 없는 할 일 찾기 (팀 보드 빈틈 메우기 2단계, docs/GAP_TODOS.md)
prep_real = os.environ.get("WHEREWE_PREP") == "real"        # 회의 준비 조사를 진짜로 (docs/PREP_AGENT.md)
prep_mode = os.environ.get("WHEREWE_PREP_MODE", "all")      # all(기본, 뒤 회의 발언을 한 번에) | fixed | agent. 개발용 평가에서 all 이 가장 나았음
if prep_mode not in ("all", "fixed", "agent"):
    raise RuntimeError("WHEREWE_PREP_MODE 는 all, fixed, agent 중 하나여야 함")
secretary_real = os.environ.get("WHEREWE_SECRETARY") == "real"   # 회의 비서를 진짜로 (docs/ASSISTANT_AGENT.md). 지난 일 조사도 같이 진짜로 돈다
secretary_mode = os.environ.get("WHEREWE_SECRETARY_MODE", "fixed")      # 개발용에서 agent 가 기준만큼 앞서지 못함 (ASSISTANT_AGENT.md 8절)
if secretary_mode not in ("agent", "fixed"):
    raise RuntimeError("WHEREWE_SECRETARY_MODE 는 agent 나 fixed 여야 함")
prep_real = prep_real or secretary_real                     # 비서가 가짜 조사 결과로 안건을 만들지 않게
ai = None                                                   # None 이면 시험용 가짜(FakeAI)
if ask_real or review_real or gap_real or prep_real:        # 모델·검색은 팀 rag 설정을 따른다
    from .real_ai import RagSearch, RealAI
    team_search = RagSearch()
    ask_search = None
    if past_search == "meeting":                            # 회의 RAG 가 실패하면 팀 RAG 로 찾는다
        from wherewe.meeting_rag.serve import MeetingRagSearch
        ask_search = MeetingRagSearch(fallback=team_search)
    prep_rag = ask_search                                   # 회의 준비 조사는 늘 회의 RAG 를 쓴다 (할 일 → 뒤 회의 보고 연결이 필요)
    if prep_real and prep_rag is None:
        from wherewe.meeting_rag.serve import MeetingRagSearch
        prep_rag = MeetingRagSearch()
    ai = RealAI(real_ask=ask_real, real_review=review_real, ask_mode=ask_mode, search=team_search, ask_search=ask_search,
                real_prep=prep_real, prep_mode=prep_mode, prep_rag=prep_rag, real_secretary=secretary_real, secretary_mode=secretary_mode)

live = None
if assistant_real:
    from .real_ai import RagSearch, default_llm
    from .live_assistant import LiveAssistant
    scan_wait = float(os.environ.get("WHEREWE_SCAN_WAIT_S", "45"))   # 보드가 안 따라와도 이만큼 지난 줄은 읽음. 0 이면 보드만 기다림 (docs/LIVE_SCAN_WAIT.md)
    workers = int(os.environ.get("WHEREWE_ASSISTANT_WORKERS", "4"))   # ① 일꾼 수. 한 회의는 한 번에 한 일꾼 (docs/LOAD_CHECK.md 6절)
    live = LiveAssistant(pool, default_llm, search=RagSearch(), mode=assistant_mode, scan=assistant_scan, scan_wait_s=scan_wait,
                         workers=workers)
# 확정 회의록을 팀 RAG 에 넣기: 팀 RAG 가 켜져 있을 때만 (server/main.py 와 같은 조건). 처리 결과 콜백은 BACKEND_BASE_URL 로 받는다
indexer = None
if os.environ.get("RAG_DATABASE_URL"):
    from .minutes_rag import MinutesIndexer
    indexer = MinutesIndexer()
app.include_router(make_router(pool, ai=ai, on_board=live.notify if live else None, on_confirm=indexer,
                               on_utterances=live.heard if live else None))

# 보드 밖 할 일을 찾는 중인 회의. 찾는 동안 /settled 는 false 라서 화면은 결과를 받은 뒤 회의록 초안을 만든다.
# 메모리에만 둔다: 서버를 다시 켜면 비고, 그 회의는 보드 할 일만으로 초안을 만든다.
_gap_pending = set()

if review_real or assistant_real or gap_real:
    from server.main import registry, publisher
    from . import store
    from .on_end import install

    def _mark_ended(meeting_id):
        if gap_real:
            _gap_pending.add(meeting_id)
        with pool.connection() as conn:
            store.mark_ended(conn, meeting_id)

    def _before_review(meeting_id):
        """팀 처리가 끝난 뒤, ② 앞: 보드 밖 할 일 찾기(화면이 기다림) → ① 마무리."""
        if gap_real:
            try:
                with pool.connection() as conn:
                    ai.gap_todos(conn, meeting_id)
            except Exception as e:                       # 찾기가 실패해도 ① 마무리·② 는 돈다
                import logging
                logging.getLogger("wherewe.gap_todos").error("보드 밖 할 일 찾기 실패 meeting=%s error=%s", meeting_id, type(e).__name__)
            finally:
                _gap_pending.discard(meeting_id)
        if live:
            live.finish(meeting_id)

    def _run_review(meeting_id):
        if review_real:
            with pool.connection() as conn:
                ai.review(conn, meeting_id)

    def _late(meeting_id):
        """팀 마무리가 상한보다 늦게 끝났을 때: 마지막 보드의 새 후보를 ① 이 마무리 판단하고 ② 를 다시 (docs/LATE_TEAM_FINISH.md)."""
        if live:
            live.late(meeting_id)
        _run_review(meeting_id)

    install(registry, publisher, _mark_ended, _run_review, wait_s=float(os.environ.get("WHEREWE_END_WAIT_S", "300")),   # 실제 회의 기록(50줄)에서 팀 마무리가 141초 (12-15, GAP_TODOS.md)
            before_review=_before_review if (gap_real or live) else None,
            late=_late if (live or review_real) else None,                              # 151줄은 398초 (12-16, LATE_TEAM_FINISH.md)
            late_wait_s=float(os.environ.get("WHEREWE_LATE_WAIT_S", "1800")))

    # 끝 처리 중에 서버가 다시 켜졌으면 이어서 돌린다 (docs/AFTER_END_RECOVER.md). 오래된 회의는 건드리지 않는다
    def _recover():
        import threading
        from .on_end import recover

        def _gap(mid):
            with pool.connection() as conn:
                ai.gap_todos(conn, mid)

        def _pending(mid, on):
            (_gap_pending.add if on else _gap_pending.discard)(mid)
        threading.Thread(target=lambda: recover(pool, float(os.environ.get("WHEREWE_RECOVER_HOURS", "6")),
                                                gap=_gap if gap_real else None, finish=live.finish if live else None,
                                                review=_run_review if review_real else None, mark_pending=_pending),
                         name="wherewe-recover", daemon=True).start()
    _recover()


# 팀 서버가 종료 처리와 결과 전송을 다 끝냈나. 화면은 이것이 true 가 된 뒤에 회의록 초안을 만든다 (마지막 보드를 넣으려고).
from fastapi.responses import JSONResponse                   # noqa: E402
from server.main import registry as _team_registry, publisher as _team_publisher   # noqa: E402
from wherewe.team_api import team_settled                    # noqa: E402


@app.get("/wherewe/meetings/{meeting_id}/settled", tags=["회의"])
def get_settled(meeting_id: str):
    """팀 서버의 종료 처리(요약·분류·보드 마무리)와 결과 전송이 끝났으면 settled=true. 팀 /status 의 queued 와 달리 처리 중인 일감도 센다.
    보드 밖 할 일 찾기(WHEREWE_GAP_TODOS=real)가 그 회의를 아직 찾는 중이면 false."""
    if not meeting_id.isdigit():
        return JSONResponse(status_code=400, content={"error": "INVALID_INPUT", "detail": "meetingId 는 숫자여야 함"})
    return {"settled": team_settled(_team_registry, _team_publisher, meeting_id) and int(meeting_id) not in _gap_pending}
