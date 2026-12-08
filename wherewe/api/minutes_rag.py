"""확정 회의록을 팀 RAG 에 넣는다.

화면에서 회의록을 확정하면(PUT .../minutes, status=confirmed) 이 서버가 백엔드 역할로 회의록을 팀 RAG 접수 대기열에 넣는다.
팀 작업자가 조각을 나누고 임베딩한 뒤 콜백(POST /internal/wherewe/rag-documents)으로 알려 주면, 회의와 RAG 문서를 잇는다
(wherewe_meetings.minutes_doc_id). 그때부터 같은 모임의 다음 회의에서 질문하기·①·② 가 이 회의록을 지난 회의록으로 찾는다.
모델은 부르지 않는다 (임베딩은 팀의 로컬 모델).

문서 번호는 DOC_OFFSET + 회의 번호다. 같은 DB 에 평가용 회의록(번호 101~990003)이 들어 있어서 겹치지 않게 떼어 둔다.
"""
import logging
import os
import re

from . import store

log = logging.getLogger("wherewe.minutes_rag")

DOC_OFFSET = 1_000_000_000
CALLBACK_PATH = "/internal/wherewe/rag-documents"
EMPTY_SECTION = "해당 내용 없음"           # 팀 회의록 초안이 빈 칸에 쓰는 글. 팀 RAG 는 이 줄을 넣지 않는다
_NUMBERED = re.compile(r"^\d{1,3}\.\s*")


def doc_id_of(meeting_id):
    return DOC_OFFSET + meeting_id


def meeting_of(doc_id):
    """RAG 문서 번호 → 회의 번호. WhereWe 가 넣은 문서가 아니면 None."""
    return doc_id - DOC_OFFSET if isinstance(doc_id, int) and doc_id > DOC_OFFSET else None


def _line(it, todo_sec):
    text = (it.get("text") or "").strip()
    if not text:
        return None
    if it.get("label"):
        text = f"{it['label'].strip()}: {text}"
    if todo_sec or it.get("isTodo"):            # store.minutes_todos 와 같은 규칙, 같은 "할 일 (담당 X, 기한 Y)" 모양
        extra = [f"담당 {it['owner'].strip()}"] if (it.get("owner") or "").strip() else []
        if (it.get("due") or "").strip():
            extra.append(f"기한 {it['due'].strip()}")
        if extra:
            text += f" ({', '.join(extra)})"
    return "- " + " ".join(text.split())        # 줄바꿈이 섞여도 한 줄로


def team_minutes(meeting, minutes):
    """WhereWe 회의(get_meeting)와 확정 회의록(get_minutes) → 팀 확정 회의록 형식 formatVersion 1.0.
    절 제목의 "1. " 번호는 뗀다 (팀 RAG 가 절 이름을 맥락 "[결정 사항]" 으로 붙이므로). 빈 절은 "해당 내용 없음"."""
    sections = []
    for sec in minutes["doc"]:
        title = _NUMBERED.sub("", sec["title"]).strip() or sec["title"]
        todo_sec = "할 일" in title
        lines = [ln for ln in (_line(it, todo_sec) for it in sec["items"]) if ln]
        sections.append({"title": title, "content": "\n".join(lines) or EMPTY_SECTION})
    start = meeting.get("started_at") or meeting.get("meeting_date") or meeting["created_at"]
    out = {"formatVersion": "1.0", "meetingId": meeting["id"], "meetingStartAt": start.isoformat(), "sections": sections}
    if minutes.get("confirmedAt"):
        out["confirmedAt"] = minutes["confirmedAt"].isoformat()
    return out


class MinutesIndexer:
    """make_router(on_confirm=...) 에 끼운다. 확정 직후와 다시 보내기 API 에서 부른다.
    submit: 시험에서 가짜로 바꿔 끼운다 (기본은 team_api.submit_minutes). callback_base 가 없으면 보내지 않는다."""

    def __init__(self, callback_base=None, submit=None):
        self.callback_base = (callback_base if callback_base is not None else os.environ.get("BACKEND_BASE_URL", "")).rstrip("/")
        if submit is None:
            from ..team_api import submit_minutes as submit
        self.submit = submit

    def __call__(self, conn, meeting_id):
        """돌려주는 값: sent | ready | not_sent (이유는 회의록 표 rag_error). 확정본이 없으면 None.
        팀에 같은 버전이 이미 있으면 팀은 작업·콜백을 만들지 않으므로, 팀 문서가 ready 면 여기서 바로 잇는다."""
        m, mn = store.get_meeting(conn, meeting_id), store.get_minutes(conn, meeting_id)
        if m is None or mn is None or mn["status"] != "confirmed":
            return None
        if not self.callback_base:
            return self._not_sent(conn, meeting_id, "BACKEND_BASE_URL 이 없어 처리 결과를 받을 주소를 모름")
        try:
            result = self.submit(doc_id_of(meeting_id), mn["version"], m["workspace_id"], f"{m['title']} 회의록",
                                 team_minutes(m, mn), self.callback_base + CALLBACK_PATH)
        except Exception as e:                   # RAG 가 꺼졌거나 DB 오류: 회의록 저장은 그대로 두고 이유만 남긴다
            return self._not_sent(conn, meeting_id, f"접수 실패 ({type(e).__name__})")
        log.info("확정 회의록 RAG 접수 meeting=%s version=%s 결과=%s", meeting_id, mn["version"], result)
        if result["ignored"]:
            return self._not_sent(conn, meeting_id, "팀 RAG 에 더 새 버전이 있어 무시됨")
        if not result["enqueued"] and result["status"] == "ready":
            store.minutes_rag_result(conn, meeting_id, mn["version"], True, doc_id_of(meeting_id))
            return "ready"
        store.set_minutes_rag(conn, meeting_id, "sent")      # 새 작업이거나 팀이 아직 처리 중 → 콜백을 기다린다
        return "sent"

    @staticmethod
    def _not_sent(conn, meeting_id, why):
        store.set_minutes_rag(conn, meeting_id, "not_sent", why)
        log.warning("확정 회의록 RAG 못 보냄 meeting=%s 이유=%s", meeting_id, why)
        return "not_sent"
