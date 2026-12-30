"""서버(wherewe/api)에서 회의 RAG 를 쓴다. 세 칸 답변의 '지난 회의록' 검색을 팀 RAG 대신 이것으로 한다 (WHEREWE_PAST_SEARCH=meeting).

색인 (찾기 직전에, 필요한 회의만)
  - 대상: store.earlier_minutes 가 준 회의 (같은 모임에서 앞선, 회의록 문서가 이어진 회의). 팀 RAG 에서 ready 인 회의록만 쓴다
  - 회의록 글: 팀 rag_chunks 를 칸(location.heading)별로 다시 모은다. 확정 회의록 원문은 팀 대기열이 처리한 뒤 지우기 때문이다
  - 발언: wherewe_utterances
  - 회의록 버전·발언 수·만드는 법(RECIPE)이 기록(wherewe_rag_index_state)과 같으면 다시 하지 않는다
  - 색인 LLM: 회의 읽기(이유·미결 주제)는 새로 색인하는 회의마다 1번, 보고 잇기·바뀜 잇기는 새로 색인한 회의부터 뒤 회의마다 1번씩
    기록은 연결까지 다 만든 뒤에 남긴다. 중간에 실패하면 다음 검색 때 그 회의부터 다시 한다
검색: v5 설정(V5). 질문 읽기 LLM 1번. 질문 읽기가 실패하면 규칙만으로 읽는다
실패: 색인·검색이 실패하면 fallback(팀 RAG 검색)으로 찾는다. 돌려주는 목록의 info.via 로 어느 쪽인지 남긴다
"""
import contextlib
import logging
import threading
from datetime import date

from .index import Config, index_meeting, link_reasons, link_reports, link_supersede, search
from .units import DECISION, add_aliases, alias_items, kdate, meeting_units, topic_of, topic_units

log = logging.getLogger("wherewe.meeting_rag")

# v5 본 설정. 평가기의 own-v5 와 같다 (eval/retrieval_eval.py, 시험이 같은지 확인한다)
V5 = Config(reports="status", reasons=2, topics=True, read="or", dedupe=True, record_todo=False, supersede=True, reason_top=True)
V6 = Config(reports="status", reasons=2, topics=True, read="or", dedupe=True, record_todo=False, supersede=True, reason_top=True,
            aliases=True)                # v5 + 색인 때 다른 이름 (docs/SERIES_F_EVAL.md 3-2, 개발에서 채택)
UNITS_VERSION = "u6"            # 단위 만드는 법(units.py)을 바꾸면 올린다 → 서버가 다음 검색 때 다시 색인한다. u6: 글 앞 "이름: "을 화자로 뗌 (12-15)
EDGE_HEADINGS = ("머리글", "바닥글")
SEARCH_K = 10                   # 검색 평가처럼 10개를 받아 앞 k 개를 쓴다. search 안의 보고·바뀜 잇기가 상위 k 안에서 고르므로
                                # k 가 다르면 순위가 달라질 수 있다 (평가에서 잰 순위와 같게)
LOCK_KEY = 74_201_018           # 같은 작업공간 색인을 여러 프로세스가 동시에 하지 않게 (pg_advisory_lock(key, workspace))


class Hits(list):
    """검색 결과 목록 + info (via, 새로 색인한 회의 수, 검색에 쓴 LLM 호출·토큰)"""
    info: dict

    def __init__(self, items=(), **info):
        super().__init__(items)
        self.info = info


def recipe(emb, cfg: Config | None = None) -> str:
    from .links import ALIAS_PROMPT_ID, PROMPT_ID, SUPERSEDE_PROMPT_ID
    alias = f"|{ALIAS_PROMPT_ID}" if cfg is not None and cfg.aliases else ""     # 다른 이름을 켜고 끄면 다시 색인한다
    return f"{emb.model_id}|{UNITS_VERSION}|{PROMPT_ID}|{SUPERSEDE_PROMPT_ID}{alias}"


def minutes_from_chunks(conn, workspace_id: int, doc_id: int):
    """팀 RAG 의 회의록 조각 → (문서 버전, {"sections": [{title, content}]}, 회의 시작 날짜). ready 가 아니면 None.
    조각은 회의록 칸의 한 줄이다 (rag/loaders/minutes.py). 아주 긴 줄은 팀이 문장으로 나눠 두어 여기서도 여러 줄이 된다."""
    doc = conn.execute("SELECT doc_version, status, meeting_started_at FROM rag_documents "
                       "WHERE source_type = 'minutes' AND doc_id = %s AND workspace_id = %s", (doc_id, workspace_id)).fetchone()
    if not doc or doc[1] != "ready":
        return None
    rows = conn.execute("SELECT content, location FROM rag_chunks WHERE source_type = 'minutes' AND doc_id = %s "
                        "AND doc_version = %s ORDER BY chunk_index", (doc_id, doc[0])).fetchall()
    sections = {}
    for content, loc in rows:
        heading = (loc or {}).get("heading") or ""
        if heading not in EDGE_HEADINGS:
            sections.setdefault(heading, []).append(content)
    started = doc[2].date() if doc[2] else None
    return doc[0], {"sections": [{"title": t, "content": "\n".join(lines)} for t, lines in sections.items()]}, started


def _utterances(conn, meeting_id: int) -> list[dict]:
    """화면에서 적은 발언은 화자 칸이 비고 글이 "이름: 말"이다. 글 앞 이름을 화자로 떼야 짧은 답("그렇습니다.")이
    맞장구로 걸러지고 화자도 제대로 붙는다 (실제 회의 기록 12-15, docs/REAL_MEETING.md 8-5 의 1번)."""
    from ..agents.tools import speaker_and_text
    rows = conn.execute("SELECT seq, speaker, text FROM wherewe_utterances WHERE meeting_id = %s ORDER BY seq", (meeting_id,)).fetchall()
    out = []
    for seq, speaker, text in rows:
        who, said = speaker_and_text({"speaker": speaker, "text": text})
        out.append({"id": str(seq), "speaker": who or "참석자", "text": said})
    return out


def _day(conn, meeting: dict, started: date | None) -> date:
    if meeting.get("meetingDate"):
        return meeting["meetingDate"]
    if started:
        return started
    return conn.execute("SELECT created_at::date FROM wherewe_meetings WHERE id = %s", (meeting["id"],)).fetchone()[0]


def ensure_indexed(conn, emb, llms, workspace_id: int, meetings: list[dict], cfg: Config | None = None) -> tuple[list[int], int]:
    """meetings: store.earlier_minutes 결과 (회의 순서대로, id·docId·meetingDate). 색인이 있는 회의 번호 목록과 새로 색인한 회의 수.
    llms: {"reader": MeetingReader, "reports": ReportLinker, "supersede": DecisionLinker, "aliases": AliasReader} (부를 때 만든다)
    cfg.aliases 면 결정·할 일 임베딩 글에 다른 이름을 붙인다 (v6)"""
    rcp = recipe(emb, cfg)
    state = {r[0]: r[1:] for r in conn.execute(
        "SELECT meeting_id, doc_id, doc_version, utterances, recipe FROM wherewe_rag_index_state WHERE meeting_id = ANY(%s)",
        ([m["id"] for m in meetings],)).fetchall()}
    ready, first, fresh = [], None, []
    for m in meetings:
        got = minutes_from_chunks(conn, workspace_id, m["docId"])
        if got is None:                                  # 팀 RAG 가 아직 회의록을 넣는 중이면 이번 검색에서는 뺀다
            continue
        version, minutes, started = got
        utts = _utterances(conn, m["id"])
        ready.append((m["id"], utts))
        if state.get(m["id"]) == (m["docId"], version, len(utts), rcp):
            continue
        day = _day(conn, m, started)
        topic = topic_of(minutes) or m.get("title") or ""
        units = meeting_units(minutes, utts, day, topic)
        if cfg is not None and cfg.aliases:
            add_aliases(units, llms["aliases"]()(alias_items(units), utts))
        decs = [(str(i), u.text.split("결정: ", 1)[1]) for i, u in enumerate(x for x in units if x.kind == DECISION)]
        reasons, topics = llms["reader"]()(decs, utts)
        units += topic_units(topics, day, topic)
        index_meeting(conn, emb, workspace_id, m["id"], day, units)
        link_reasons(conn, workspace_id, m["id"], reasons)
        fresh.append((m["id"], m["docId"], version, len(utts), len(units)))
        first = len(ready) - 1 if first is None else first
    if first is not None:
        link_reports(conn, workspace_id, ready, llms["reports"](), start=first)
        link_supersede(conn, workspace_id, [mid for mid, _ in ready], llms["supersede"](), start=first)
        with conn.transaction():
            for mid, doc_id, version, n_utt, n_units in fresh:
                conn.execute("INSERT INTO wherewe_rag_index_state (meeting_id, workspace_id, doc_id, doc_version, utterances, recipe, units) "
                             "VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (meeting_id) DO UPDATE SET doc_id = EXCLUDED.doc_id, "
                             "doc_version = EXCLUDED.doc_version, utterances = EXCLUDED.utterances, recipe = EXCLUDED.recipe, "
                             "units = EXCLUDED.units, indexed_at = now()", (mid, workspace_id, doc_id, version, n_utt, rcp, n_units))
    return [mid for mid, _ in ready], len(fresh)


class MeetingRagSearch:
    """RealAI 의 검색 자리에 끼운다: search(workspace_id, docs, query, k) -> [{doc, title, text, score}] (+ info).
    연결·임베딩 모델·LLM 은 처음 쓸 때 만든다. 시험에서는 conn·emb·llm 을 끼운다.
    한 프로세스 안에서는 검색을 하나씩 한다 (연결 하나를 같이 쓰므로).
    caches: {"reader", "reports", "supersede", "query"} → LLM 답 캐시 파일 (평가에서 검색 평가의 캐시를 그대로 쓸 때). 서버는 없음(메모리만)"""

    def __init__(self, url=None, conn=None, emb=None, llm=None, timeout_s=None, fallback=None, cfg: Config = V6, caches=None):
        self.url, self.conn, self.emb, self.llm, self.timeout_s = url, conn, emb, llm, timeout_s
        self.fallback, self.cfg, self.caches = fallback, cfg, caches or {}
        self._lock = threading.Lock()
        self._reader = self._qreader = self._reports = self._supersede = self._aliases = None
        self.last_usage = (0, 0, 0)

    def _model(self):
        if self.llm is None:
            from ..team_api import make_llm
            self.llm, t = make_llm()
            self.timeout_s = self.timeout_s or t
        return self.llm, self.timeout_s or 40.0

    def _llms(self):
        from .links import AliasReader, DecisionLinker, MeetingReader, ReportLinker

        def make(attr, cls):
            def get():
                if getattr(self, attr) is None:
                    setattr(self, attr, cls(*self._model(), self.caches.get(attr[1:]), max_calls=None))
                return getattr(self, attr)
            return get
        return {"reader": make("_reader", MeetingReader), "reports": make("_reports", ReportLinker),
                "supersede": make("_supersede", DecisionLinker), "aliases": make("_aliases", AliasReader)}

    def _usage(self):
        objs = [o for o in (self._reader, self._qreader, self._reports, self._supersede, self._aliases) if o is not None]
        return (sum(o.calls for o in objs), sum(o.input_tokens for o in objs), sum(o.output_tokens for o in objs))

    def _connect(self):
        if self.conn is None or self.conn.closed:
            from ..db.db import database_url
            from ..team_api import connect as team_connect
            self.conn = team_connect(url=self.url or database_url())       # autocommit 연결 (팀 rag.db)
        if self.emb is None:
            from ..team_api import embedder
            self.emb = embedder(threads=2)
        return self.conn

    def __call__(self, workspace_id, docs, query, k=5):
        try:
            with self._lock:
                return self._search(workspace_id, docs, query, k)
        except Exception as e:
            log.error("회의 RAG 검색 실패 error=%s", type(e).__name__)
            if self.fallback is None:
                raise
            return Hits(self.fallback(workspace_id, docs, query, k), via="team", fallbackFrom=type(e).__name__)

    @contextlib.contextmanager
    def locked(self):
        """연결을 잠깐 빌려준다 (history.py 가 단위·연결·발언을 읽을 때)"""
        with self._lock:
            yield self._connect()

    def prepare(self, workspace_id, docs) -> list[int]:
        """찾지 않고 색인만 한다. 색인이 있는 회의 번호. 쓴 LLM 은 last_usage (호출, 입력, 출력)"""
        with self._lock:
            conn = self._connect()
            before = self._usage()
            ids, _ = self._ensure(conn, workspace_id, docs)
            self.last_usage = tuple(a - b for a, b in zip(self._usage(), before))
            return ids

    def _ensure(self, conn, workspace_id, docs):
        conn.execute("SELECT pg_advisory_lock(%s, %s)", (LOCK_KEY, workspace_id))
        try:
            return ensure_indexed(conn, self.emb, self._llms(), workspace_id, docs, self.cfg)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s, %s)", (LOCK_KEY, workspace_id))

    def _search(self, workspace_id, docs, query, k):
        from .rewrite import QueryReader
        conn = self._connect()
        before = self._usage()
        ids, fresh = self._ensure(conn, workspace_id, docs)
        rewrites, flags, read_error = (), None, None
        if ids and self.cfg.read:
            try:
                if self._qreader is None:
                    self._qreader = QueryReader(*self._model(), self.caches.get("query"), max_calls=None)
                r = self._qreader(query)
                rewrites, flags = r.rewrites, r.flags
            except Exception as e:                       # 질문 읽기가 안 되면 규칙만으로 읽는다
                log.error("질문 읽기 실패 error=%s", type(e).__name__)
                read_error = type(e).__name__
        found = search(conn, self.emb, workspace_id, ids, query, max(k, SEARCH_K), self.cfg, rewrites, flags)[:k] if ids else []
        meta = {d["id"]: d for d in docs}
        hits = []
        for f in found:
            d = meta[f.meeting_id]
            title = f"{d['title']} ({kdate(f.meeting_date)})"
            hits.append({"doc": d["docId"], "title": title, "text": f.text, "score": round(f.score, 3), "kind": f.kind,
                         "meetingId": f.meeting_id, "source": f.source})
        after = self._usage()
        info = {"via": "meeting", "meetings": len(ids), "indexed": fresh, "llmCalls": after[0] - before[0],
                "inputTokens": after[1] - before[1], "outputTokens": after[2] - before[2]}
        if read_error:
            info["readError"] = read_error
        return Hits(hits, **info)
