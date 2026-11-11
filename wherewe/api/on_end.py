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


def install(registry, publisher, mark_ended, run_review, wait_s=120.0, spawn=None, before_review=None):
    """registry.receive_event 를 감싼다. mark_ended(meeting_id), run_review(meeting_id) 는 호출하는 쪽이 정한다.
    before_review(meeting_id): ② 앞에서 부른다 (① 마무리). 실패해도 ② 는 돈다."""
    from input_adapter import adapt_event            # 팀 summary/ 의 입력 해석 (server.service 가 경로에 넣어 둔다)
    orig = registry.receive_event
    spawn = spawn or (lambda fn: threading.Thread(target=fn, name="wherewe-after-end", daemon=True).start())

    def receive_event(path_meeting_id, msg):
        out = orig(path_meeting_id, msg)
        try:
            if out.get("result") == "accepted" and out.get("event") == "end":
                key = adapt_event(msg)["meeting_id"]
                if str(key).isdigit():
                    spawn(lambda: _after_end(registry, publisher, key, int(key), mark_ended, run_review, wait_s, before_review))
                else:
                    log.warning("② 자동 실행 건너뜀: 회의 번호가 숫자가 아님")
        except Exception as e:                       # 훅이 망가져도 팀 서버의 응답은 그대로 나간다
            log.error("종료 훅 실패 error=%s", type(e).__name__)
        return out

    registry.receive_event = receive_event


def _after_end(registry, publisher, key, meeting_id, mark_ended, run_review, wait_s, before_review=None):
    try:
        mark_ended(meeting_id)
        if not registry.wait_idle(key, wait_s):
            log.warning("팀 처리가 %s초 안에 안 끝남 meeting=%s", wait_s, meeting_id)
        if not publisher.wait_idle(wait_s):
            log.warning("결과 전송이 %s초 안에 안 끝남 meeting=%s", wait_s, meeting_id)
        if before_review is not None:
            try:
                before_review(meeting_id)
            except Exception as e:
                log.error("② 앞 단계(① 마무리) 실패 meeting=%s error=%s", meeting_id, type(e).__name__)
        run_review(meeting_id)
    except Exception as e:
        log.error("종료 후 ② 실행 실패 meeting=%s error=%s", meeting_id, type(e).__name__)
