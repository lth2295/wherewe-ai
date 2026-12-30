"""한 모임의 지난 회의 기록을 회의 준비 조사(wherewe/agents/prep_agent.py)가 읽을 수 있게 내준다 (docs/PREP_AGENT.md).

회의는 1번부터 순서대로 부른다(모델이 긴 번호를 다루지 않게). 색인은 serve.ensure_indexed 가 만든 것을 쓴다.
  items()            조사할 항목: 할 일(todo) + 미룬 주제(topic). 같은 할 일을 다시 적은 것은 한 건으로 합친다
  search(query, n)   n번 회의보다 뒤 회의에서 찾는다 (MeetingRagSearch)
  read(n, lo, hi)    n번 회의의 발언 줄
  minutes(n)         n번 회의의 회의록 글
"""
import re
import threading
from dataclasses import dataclass, field
from datetime import date

from .index import _bare, _linked
from .serve import _utterances, minutes_from_chunks
from .units import TODO, TOPIC


@dataclass
class Item:
    key: str
    kind: str                     # todo | topic
    text: str                     # 할 일 이름 또는 "주제 제목 — 요약"
    meeting: int                  # 처음 나온 회의 번호
    owner: str | None = None
    due: date | None = None
    hints: list = field(default_factory=list)    # [{"meeting", "seq", "status", "text"}] 색인이 이어 둔 보고 발언, 회의 순서대로
    seqs: list = field(default_factory=list)     # 처음 나온 회의에서 이 주제를 말한 줄 (topic)
    refs: list = field(default_factory=list)     # [(회의 번호, 색인 단위 source)] 평가에서 정답과 맞출 때 쓴다


def todo_name(text: str) -> str:
    """색인 단위 글 → 할 일 이름. "미완료: X: 이어서 진행 중"은 X"""
    if text.split("] ", 1)[-1].startswith("미완료:"):
        return re.sub(r"\s*:\s*[^:]*$", "", _bare(text)).strip()
    return re.sub(r"\s*\(담당 [^()]*\)$", "", _bare(text)).strip()


def _plain(text: str) -> str:
    """사람이 [끝남]으로 고른 글(괄호로 담당·기한이 붙음)과 할 일 이름을 맞출 때 쓰는 꼴"""
    return re.sub(r"[\s.,·]+", "", re.sub(r"\s*\([^()]*\)\s*$", "", text or ""))


_WHO = re.compile(r"\s*(담당자?|촬영자)$")


def _grams(text: str) -> set:
    return {w[i:i + 2] for w in re.findall(r"[0-9A-Za-z가-힣]+", text) for i in range(max(1, len(w) - 1))}


def _title(topic_text: str) -> str:
    return topic_text.split(" — ", 1)[0].strip()


def _same_topic(a: str, b: str) -> bool:
    """뒤 회의에서 다시 미룬 같은 주제인가. 제목의 두 글자 묶음이 절반 이상 겹침 ("신입 발표 자리"와 "신입 발표회").
    "크리스마스 이벤트"와 "크리스마스 케이크 예약"은 다르다."""
    x, y = _grams(a), _grams(b)
    return bool(x and y) and len(x & y) / len(x | y) >= 0.5


def _about_todo(title: str, todos) -> bool:
    """담당·기한만 빈 할 일을 색인이 미룬 주제로 또 뽑은 것인가 ("포스터 담당"과 할 일 "홍보 포스터 만들기"). 할 일 쪽에서 챙긴다."""
    x = _grams(_WHO.sub("", title))
    return any((t.owner is None or t.due is None) and x and len(x & _grams(t.text)) / len(x) >= 0.5 for t in todos)


class History:
    """meetings: store.series_minutes 결과 [{"id", "title", "meetingDate", "docId"}] (회의 순서대로).
    docId 가 없는 회의(아직 확정 안 함)는 발언만 읽는다. 색인이 없어 search 에 안 나오므로 발언을 다 읽는 "all" 방식에서만 준다.
    rag: MeetingRagSearch. done: 회의 준비에서 사람이 [끝남]으로 고른 할 일 글"""

    def __init__(self, rag, workspace_id: int, meetings: list[dict], done=()):
        self.rag, self.ws, self.done = rag, workspace_id, {_plain(t) for t in done}
        self.usage, self.read_errors, self._n = {"calls": 0, "in": 0, "out": 0}, 0, threading.Lock()
        ids = set(rag.prepare(workspace_id, [m for m in meetings if m["docId"] is not None]))   # 색인하고, 회의록이 들어 있는 회의 번호만 받는다
        self._count(rag.last_usage)
        self.docs = [m for m in meetings if m["id"] in ids or m["docId"] is None]
        self.no = {m["id"]: i for i, m in enumerate(self.docs, 1)}
        self._lines = {}

    @property
    def meetings(self):
        return [{"n": i, "id": m["id"], "title": m["title"], "date": str(m["meetingDate"] or ""), "docId": m["docId"]} for i, m in enumerate(self.docs, 1)]

    @property
    def last(self):
        return len(self.docs)

    def _count(self, u):
        with self._n:
            for k, v in zip(("calls", "in", "out"), u):
                self.usage[k] += v

    def items(self) -> list[Item]:
        with self.rag.locked() as conn:
            rows = conn.execute("SELECT id, meeting_id, kind, text, owner, due, source FROM wherewe_rag_units "
                                "WHERE workspace_id = %s AND meeting_id = ANY(%s) AND kind = ANY(%s)",
                                (self.ws, list(self.no), [TODO, TOPIC])).fetchall()
            rows.sort(key=lambda r: (self.no[r[1]], r[0]))
            hints = _linked(conn, self.ws, "report", [r[0] for r in rows if r[2] == TODO])
        listed = {}                                 # 회의 번호 → 그 회의가 적은 할 일 (담당·기한은 그 회의 것)
        for uid, mid, kind, text, owner, due, _ in rows:
            if kind == TODO:
                listed.setdefault(self.no[mid], []).append(Item("", "todo", todo_name(text), self.no[mid], owner, due))
        out, by_name = [], {}
        for uid, mid, kind, text, owner, due, source in rows:
            n = self.no[mid]
            if kind == TOPIC:
                text, seqs = text.split("논의(미결): ", 1)[-1], [int(u) for u in source.get("utterances", [])]
                if _about_todo(_title(text), listed.get(n, [])):
                    continue
                old = next((t for t in out if t.kind == "topic" and t.meeting < n and _same_topic(_title(t.text), _title(text))), None)
                if old is None:
                    out.append(Item(f"topic-{uid}", "topic", text, n, seqs=seqs, refs=[(n, source)]))
                else:                               # 뒤 회의에서 또 미룸 → 처음 것에 단서로 붙인다
                    old.refs.append((n, source))
                    said = dict(self._all_lines(n))
                    old.hints += [{"meeting": n, "seq": s, "status": "again", "text": said.get(s, "")} for s in seqs]
                continue
            name = todo_name(text)
            it = by_name.get(_plain(name))
            if it is None:
                it = by_name[_plain(name)] = Item(f"todo-{uid}", "todo", name, n, owner, due)
                out.append(it)
            else:                                   # 뒤 회의에서 같은 할 일을 다시 적음 → 담당·기한은 나중 것
                it.owner, it.due = owner or it.owner, due or it.due
            it.refs.append((n, source))
            for status, f in hints.get(uid, []):
                h = {"meeting": self.no[f.meeting_id], "seq": int(f.source["utterances"][0]), "status": status, "text": _said(f.text)}
                if (h["meeting"], h["seq"]) not in {(x["meeting"], x["seq"]) for x in it.hints}:
                    it.hints.append(h)
        for it in out:
            it.hints.sort(key=lambda h: (h["meeting"], h["seq"]))
        return [it for it in out if not (it.kind == "todo" and _plain(it.text) in self.done)]

    def search(self, query: str, after: int, k: int = 6) -> list[dict]:
        docs = [m for m in self.docs[after:] if m["docId"] is not None]
        if not docs:
            return []
        hits = self.rag(self.ws, docs, query, k)
        info = getattr(hits, "info", {}) or {}
        if info.get("via") == "team":                # 회의 RAG 가 실패해 팀 RAG 로 찾은 결과에는 회의·줄 번호가 없다. 빈 결과로 두면 "말 없음"으로 읽힌다
            raise LookupError("회의 RAG 검색 실패")
        self.read_errors += "readError" in info
        self._count((info.get("llmCalls", 0), info.get("inputTokens", 0), info.get("outputTokens", 0)))
        return [{"meeting": self.no[h["meetingId"]], "kind": h["kind"], "text": _said(h["text"]),
                 "seqs": [int(u) for u in (h.get("source") or {}).get("utterances", [])]} for h in hits if h.get("meetingId") in self.no]

    def _all_lines(self, n):
        if n not in self._lines:
            with self.rag.locked() as conn:
                self._lines[n] = [(int(u["id"]), f"{u['speaker']}: {u['text']}") for u in _utterances(conn, self.docs[n - 1]["id"])]
        return self._lines[n]

    def read(self, n: int, lo: int, hi: int) -> list[dict]:
        if not 1 <= n <= self.last:
            return []
        return [{"seq": s, "text": t} for s, t in self._all_lines(n) if lo <= s <= hi]

    def minutes(self, n: int) -> str:
        if not 1 <= n <= self.last or self.docs[n - 1]["docId"] is None:
            return ""
        with self.rag.locked() as conn:
            got = minutes_from_chunks(conn, self.ws, self.docs[n - 1]["docId"])
        return "\n".join(f"[{s['title']}]\n{s['content']}" for s in got[1]["sections"]) if got else ""


def _said(text: str) -> str:
    """색인 글 앞의 "[11월 9일 회의] "를 뗀다 (회의 번호로 부르므로)"""
    return re.sub(r"^\[[^\]]+\]\s*", "", text)
