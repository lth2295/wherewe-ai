"""회의가 끝나면 ② 를 자동으로 돌리는 훅. 팀 서버(server/)는 고치지 않는다.

팀 서버는 'end' 알림을 받으면 뒤에서 요약·안건 분류·보드를 마무리하고, 마지막 보드를 백엔드(=이 서버)로 PUT 한다.
그 보드가 DB 에 들어온 뒤에야 ② 가 읽을 수 있으므로 순서는 이렇다:
  1) 팀 registry.receive_event 를 감싸서, 'end' 가 새로 받아들여졌을 때만 훅을 건다 (중복·무시된 알림은 안 건다)
  2) 바로: 회의 상태를 ended 로 바꾼다
  3) 따로 뜬 스레드에서: 팀 처리 대기열이 빌 때까지 → 팀 publisher 가 다 보낼 때까지 기다린 뒤 ② 를 돌린다
기다림이 시간 초과여도 ② 는 돌린다 (보드가 없으면 ② 가 실패 기록을 남긴다. 이전 확인 목록은 그대로).
"""
import logging
import threading

log = logging.getLogger("wherewe.on_end")


def install(registry, publisher, mark_ended, run_review, wait_s=120.0, spawn=None, before_review=None, late=None, late_wait_s=1800.0):
    """registry.receive_event 를 감싼다. mark_ended(meeting_id), run_review(meeting_id) 는 호출하는 쪽이 정한다.
    before_review(meeting_id): ② 앞에서 부른다 (① 마무리). 실패해도 ② 는 돈다.
    late(meeting_id): 팀 처리가 wait_s 안에 안 끝났으면, 끝 처리 뒤에도 late_wait_s 까지 더 기다렸다가 끝나면 한 번 부른다
    (늦게 온 마지막 보드로 ①·② 다시, docs/LATE_TEAM_FINISH.md)."""
    from input_adapter import adapt_event            # 팀 summary/ 의 입력 해석 (server.service 가 경로에 넣어 둔다)
    orig = registry.receive_event
    spawn = spawn or (lambda fn: threading.Thread(target=fn, name="wherewe-after-end", daemon=True).start())

    def receive_event(path_meeting_id, msg):
        out = orig(path_meeting_id, msg)
        try:
            if out.get("result") == "accepted" and out.get("event") == "end":
                key = adapt_event(msg)["meeting_id"]
                if str(key).isdigit():
                    spawn(lambda: _after_end(registry, publisher, key, int(key), mark_ended, run_review, wait_s, before_review,
                                             late, late_wait_s))
                else:
                    log.warning("② 자동 실행 건너뜀: 회의 번호가 숫자가 아님")
        except Exception as e:                       # 훅이 망가져도 팀 서버의 응답은 그대로 나간다
            log.error("종료 훅 실패 error=%s", type(e).__name__)
        return out

    registry.receive_event = receive_event


def _after_end(registry, publisher, key, meeting_id, mark_ended, run_review, wait_s, before_review=None, late=None, late_wait_s=1800.0):
    team_done = sent = True
    try:
        mark_ended(meeting_id)
        team_done = registry.wait_idle(key, wait_s)
        if not team_done:
            log.warning("팀 처리가 %s초 안에 안 끝남 meeting=%s", wait_s, meeting_id)
        sent = publisher.wait_idle(wait_s)
        if not sent:
            log.warning("결과 전송이 %s초 안에 안 끝남 meeting=%s", wait_s, meeting_id)
        if before_review is not None:
            try:
                before_review(meeting_id)
            except Exception as e:
                log.error("② 앞 단계(① 마무리) 실패 meeting=%s error=%s", meeting_id, type(e).__name__)
        run_review(meeting_id)
    except Exception as e:
        log.error("종료 후 ② 실행 실패 meeting=%s error=%s", meeting_id, type(e).__name__)
    if late is None or (team_done and sent):
        return
    try:                                             # 늦게 끝난 팀 마무리: 마지막 보드가 오면 ①·② 를 다시 맞춘다
        if registry.wait_idle(key, late_wait_s) and publisher.wait_idle(late_wait_s):
            log.warning("팀 처리가 늦게 끝나 마지막 보드로 다시 맞춤 meeting=%s", meeting_id)
            late(meeting_id)
        else:
            log.warning("팀 처리가 %s초를 더 기다려도 안 끝남 meeting=%s", late_wait_s, meeting_id)
    except Exception as e:
        log.error("늦은 반영 실패 meeting=%s error=%s", meeting_id, type(e).__name__)


def recover(pool, hours, gap=None, finish=None, review=None, mark_pending=None):
    """서버가 켜질 때: 끝난 지 hours 안인 회의 중 끝 처리가 덜 된 것을 이어서 돌린다 (docs/AFTER_END_RECOVER.md).
    gap/finish/review(meeting_id) 는 켜진 단계만 준다. 팀 처리는 기다리지 않는다 (다시 켠 팀 서버는 그 회의를 모른다).
    mark_pending(meeting_id, on): 찾기를 하는 동안 화면이 기다리게. 돌린 회의와 단계 목록을 돌려준다."""
    from . import store
    if not hours or hours <= 0:
        return []
    with pool.connection() as conn:
        rows = store._all(conn, "SELECT id FROM wherewe_meetings WHERE status = 'ended' AND ended_at > now() - make_interval(secs => %s) "
                                "ORDER BY id", (float(hours) * 3600,))
        todo = []
        for r in rows:
            kinds = {x["kind"] for x in store.list_runs(conn, r["id"])}
            steps = []
            if gap is not None and "gap_todos" not in kinds:
                steps.append("gap")
            if review is not None and "review" not in kinds:
                steps.append("review")
            if steps:
                todo.append((r["id"], (["gap"] if "gap" in steps else []) + (["finish"] if finish is not None else []) +
                             (["review"] if "review" in steps else [])))
    done = []
    for mid, steps in todo:
        log.warning("끝 처리 이어서 돌림 meeting=%s steps=%s", mid, steps)
        for step in steps:
            try:
                if step == "gap":
                    if mark_pending:
                        mark_pending(mid, True)
                    try:
                        gap(mid)
                    finally:
                        if mark_pending:
                            mark_pending(mid, False)
                elif step == "finish":
                    finish(mid)
                else:
                    review(mid)
            except Exception as e:                   # 한 단계가 실패해도 다음 단계·다음 회의는 돈다
                log.error("끝 처리 이어서 돌리기 실패 meeting=%s step=%s error=%s", mid, step, type(e).__name__)
        done.append((mid, steps))
    return done
