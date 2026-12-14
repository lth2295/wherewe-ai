"""검색 평가. 기준: v2 RETRIEVAL_EVAL.md, v3 RETRIEVAL_EVAL_V3.md, v4 RETRIEVAL_EVAL_V4.md (wherewe/docs, 모두 고정).
검색 자체는 LLM 을 부르지 않는다 (own-rw 계열만 질문 다시 쓰기에 LLM 을 쓰고, 결과는 캐시한다).

  python wherewe/eval/retrieval_eval.py --retriever team --split dev
  python wherewe/eval/retrieval_eval.py --retriever team --split final     # 최종은 방식마다 한 번만
  python wherewe/eval/retrieval_eval.py --retriever own-v3 --split all     # v3 개발용 = v2 질문 전체
  python wherewe/eval/retrieval_eval.py --retriever own-v3 --set v3 --split final
  python wherewe/eval/retrieval_eval.py --retriever own-v4 --set v3 --split all     # v4 개발용 = v2 전체 + v3 전체
  python wherewe/eval/retrieval_eval.py --retriever own-v4 --set v4 --split final

검색기는 retrieve(question, series, k) -> [Hit] 하나만 있으면 된다. Hit.refs 는 그 결과가 담은
항목 번호(D04, TB06)나 발언 번호(A2-u018)들이다. 새 검색기는 RETRIEVERS 에 등록한다.
DB 접속은 RAG_DATABASE_URL (시험 DB 로 돌리려면 RAG_TEST_DATABASE_URL 값을 넣는다).
"""
import argparse, json, pathlib, sys, time
from dataclasses import dataclass, field

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
SYN = ROOT / "wherewe/data/synthetic"
SERIES = {"A": ["A1", "A2", "A3", "A4", "A5", "A6"], "B": ["B1", "B2", "B3", "B4"]}
for _s in ("C", "D", "E", "F"):                       # C·D·E: v3·v4·v5 최종용, F: v6 최종용 (각 버전 규칙을 고정한 뒤에 만든 회의)
    if (SYN / f"{_s}1.labels.json").exists():
        SERIES[_s] = sorted(p.name.split(".")[0] for p in SYN.glob(f"{_s}*.labels.json"))
QUESTION_SETS = {"v2": "questions_retrieval.json", "v3": "questions_retrieval_v3.json", "v4": "questions_retrieval_v4.json",
                 "v5": "questions_retrieval_v5.json",
                 "v6": "questions_retrieval_v6.json"}
WS = 1
KMAX = 10


@dataclass
class Hit:
    refs: set
    text: str
    score: float = 0.0
    meta: dict = field(default_factory=dict)


# ── 정답 판정 ──

def key_utterances():
    """항목 번호 → 핵심 발언. 결정은 제안·확정 발언, 할 일은 근거 발언 전부 (동의 발언은 뺀다)."""
    out = {}
    for ms in SERIES.values():
        for m in ms:
            lab = json.load(open(SYN / f"{m}.labels.json", encoding="utf-8"))
            for d in lab["decisions"]:
                ev = d["evidence"]
                out[d["id"]] = set(ev.get("proposal", []) + ev.get("confirm", [])) if isinstance(ev, dict) else set(ev)
            for t in lab["action_items"]:
                out[t["id"]] = set(t["evidence"])
    return out


def covers(hit, g, keys):
    return g in hit.refs or bool(hit.refs & keys.get(g, set()))


def first_rank(hits, golds, keys):
    for r, h in enumerate(hits, 1):
        if any(covers(h, g, keys) for g in golds):
            return r
    return None


def score_question(q, hits, keys):
    cat, gold = q["category"], q["gold"]
    row = {"id": q["id"], "category": cat, "question": q["question"],
           "top": [{"refs": sorted(h.refs), "text": h.text[:60], "score": round(h.score, 3)} for h in hits[:5]],
           "chars5": sum(len(h.text) for h in hits[:5]),
           "top1_score": round(hits[0].score, 4) if hits else None}
    if cat == "N":
        return row
    if cat == "M":
        found = [g for g in gold if any(covers(h, g, keys) for h in hits[:10])]
        row.update(recall10=len(found) / len(gold), all10=len(found) == len(gold), missing=sorted(set(gold) - set(found)))
        return row
    if cat == "V":
        latest, old = q["latest"], [g for g in gold if g != q["latest"]]
        rl, ro = first_rank(hits[:10], [latest], keys), first_rank(hits[:10], old, keys)
        row.update(latest_rank=rl, old_rank=ro, latest5=rl is not None and rl <= 5,
                   latest_first=rl is not None and (ro is None or rl <= ro))
        return row
    r = first_rank(hits[:10], gold, keys)                 # P, O, W
    row.update(rank=r, hit1=r == 1, hit5=r is not None and r <= 5, rr=1 / r if r else 0.0)
    return row


def summarize(rows):
    by = {}
    for r in rows:
        by.setdefault(r["category"], []).append(r)
    out = {}
    for cat, rs in by.items():
        n = len(rs)
        s = {"n": n, "chars5": round(sum(r["chars5"] for r in rs) / n)}
        if cat in "POW":
            s.update(hit1=sum(r["hit1"] for r in rs), hit5=sum(r["hit5"] for r in rs),
                     mrr=round(sum(r["rr"] for r in rs) / n, 3))
        elif cat == "M":
            s.update(recall10=round(sum(r["recall10"] for r in rs) / n, 3), all10=sum(r["all10"] for r in rs))
        elif cat == "V":
            s.update(latest5=sum(r["latest5"] for r in rs), latest_first=sum(r["latest_first"] for r in rs))
        elif cat == "N":
            sc = [r["top1_score"] for r in rs if r["top1_score"] is not None]
            s.update(top1_mean=round(sum(sc) / len(sc), 3) if sc else None)
        out[cat] = s
    ans = [r["top1_score"] for r in rows if r["category"] != "N" and r["top1_score"] is not None]
    out["_answerable_top1_mean"] = round(sum(ans) / len(ans), 3) if ans else None
    return out


# ── 검색기: 팀 RAG (회의록만, 벡터) ──

class TeamRetriever:
    """팀 rag.search 를 그대로 쓴다. 회의록 한 줄 = 조각 하나. 줄 → 항목 번호는 minutes/*.map.json."""
    name = "team"

    def __init__(self):
        from wherewe.team_api import connect, embedder
        from rag.loaders.minutes import section_lines
        self.conn, self.emb = connect(), embedder(threads=2)
        self.docs, self.line_items = {}, {}
        for s, ms in SERIES.items():
            for m in ms:
                mins = json.load(open(SYN / "minutes" / f"{m}.minutes.json", encoding="utf-8"))
                mp = json.load(open(SYN / "minutes" / f"{m}.minutes.map.json", encoding="utf-8"))
                self.docs.setdefault(s, []).append((m, mins))
                for sec in mins["sections"]:
                    ids = mp["lines"].get(sec["title"], [])
                    for i, text in enumerate(section_lines(sec["content"])):
                        self.line_items[(mins["meetingId"], text)] = set(ids[i:i + 1])
        self._ingest_missing()

    def _ingest_missing(self):
        with self.conn.cursor() as cur:
            cur.execute("SELECT doc_id FROM rag_documents WHERE workspace_id = %s AND source_type = 'minutes' "
                        "AND embed_model = %s", (WS, self.emb.model_id))
            have = {r[0] for r in cur.fetchall()}
        from rag.chunking import split_pieces
        from rag.config import CHUNK_TOKENS
        from rag.loaders.minutes import load_minutes
        from wherewe.team_api import store_minutes
        for ms in self.docs.values():
            for m, mins in ms:
                if mins["meetingId"] in have:
                    continue
                chunks = split_pieces(load_minutes(mins).pieces, self.emb.passage_tokens,
                                      min(CHUNK_TOKENS, self.emb.max_tokens))
                n = store_minutes(self.conn, mins["meetingId"], "1", WS, f"{m} 회의록", chunks,
                                  self.emb.embed_passages([c.embed_text for c in chunks]), self.emb.model_id)
                print(f"  넣음: {m} 회의록 조각 {n}개")

    def __call__(self, question, series, k):
        from wherewe.team_api import search_minutes
        ids = [mins["meetingId"] for _, mins in self.docs[series]]
        hits = search_minutes(self.conn, self.emb, WS, ids, question, k)
        return [Hit(self.line_items.get((h.doc_id, h.content), set()), h.content, h.score) for h in hits]


# ── 검색기: 내 회의 RAG (wherewe/meeting_rag) ──

OWN_WS = {"A": 101, "B": 102, "C": 103, "D": 104, "E": 105, "F": 106}        # 시리즈마다 워크스페이스 하나 (팀 기준점의 WS 와 따로)


REWRITE_CACHE = ROOT / "wherewe/eval/cache/query_rewrite.json"     # 저장소에 올린다 (다시 돌려도 돈이 안 들고 결과가 같게)
LINK_CACHE = ROOT / "wherewe/eval/cache/report_links.json"         # 할 일 ↔ 보고 발언 잇기 (LLM) 결과. 저장소에 올린다
ALIAS_CACHE = ROOT / "wherewe/eval/cache/alias_read.json"           # (v6) 결정·할 일의 다른 이름 (LLM). 저장소에 올린다
READ_CACHE = ROOT / "wherewe/eval/cache/meeting_read.json"          # 결정 이유·미결 주제 뽑기 (LLM) 결과. 저장소에 올린다
QREAD_CACHE = ROOT / "wherewe/eval/cache/query_read.json"           # (v4) 질문 다시 쓰기 + 질문 종류 (LLM). 저장소에 올린다
SUPERSEDE_CACHE = ROOT / "wherewe/eval/cache/supersede_links.json"  # (v4) 결정 ↔ 바꾼 결정 (LLM). 저장소에 올린다
REWRITE_SAMPLE = 0      # --rw-sample N: 다시 쓰기를 새로 받아 따로 저장 (LLM 답이 매번 달라 결과가 흔들리는 폭을 잴 때)


class OwnRetriever:
    """결정·할 일·발언 단위 색인. 검색기는 라벨을 보지 않는다. 결과 → 정답 번호 매핑만 여기서 map.json 으로 한다."""
    cfg_kwargs: dict = {}
    rewrite: bool = False

    def __init__(self):
        from datetime import datetime
        from wherewe.db.db import connect as wconnect
        from wherewe.db.migrate import migrate
        from wherewe.meeting_rag.index import Config, index_meeting
        from wherewe.meeting_rag.units import meeting_units
        from wherewe.team_api import embedder
        self.cfg = Config(**self.cfg_kwargs)
        self.conn, self.emb = wconnect(), embedder(threads=2)
        migrate(self.conn)
        self.rewriter = None
        if self.rewrite:
            from wherewe.meeting_rag.rewrite import QueryReader, QueryRewriter
            from wherewe.team_api import make_llm
            llm, tmo = make_llm()
            base, cls = (QREAD_CACHE, QueryReader) if self.cfg.read else (REWRITE_CACHE, QueryRewriter)
            cache = base if not REWRITE_SAMPLE else base.with_suffix(f".s{REWRITE_SAMPLE}.json")
            self.rewriter = cls(llm, tmo, cache)
        self.meetings, self.maps, self.linker, self.reader, self.superseder, self.aliaser = {}, {}, None, None, None, None
        self.topics = {}                    # (qr3) 시리즈별 [(날짜 글, 회의 주제)]
        from wherewe.meeting_rag.units import DECISION, topic_units
        from wherewe.meeting_rag.index import link_reasons
        for s, ms in SERIES.items():
            changed, talks = False, []
            for m in ms:
                mins = json.load(open(SYN / "minutes" / f"{m}.minutes.json", encoding="utf-8"))
                mp = json.load(open(SYN / "minutes" / f"{m}.minutes.map.json", encoding="utf-8"))
                utts = [json.loads(line) for line in open(SYN / f"{m}.script.jsonl", encoding="utf-8")]
                mid, day = mins["meetingId"], datetime.fromisoformat(mins["meetingStartAt"]).date()
                self.meetings.setdefault(s, []).append(mid)
                from wherewe.meeting_rag.units import kdate, topic_of
                self.topics.setdefault(s, []).append((kdate(day), topic_of(mins)))
                self.maps[mid] = mp["lines"]
                units = meeting_units(mins, utts, day, todo_meta=self.cfg.todo_meta, embed_topic=self.cfg.embed_topic)
                if self.cfg.aliases:                    # (v6) 회의록 결정·할 일 임베딩 글에 다른 이름
                    from wherewe.meeting_rag.units import add_aliases, alias_items
                    add_aliases(units, self._aliaser()(alias_items(units), utts))
                reasons = []
                if self.cfg.topics or self.cfg.reasons:
                    from wherewe.meeting_rag.units import topic_of
                    decs = [(str(i), u.text.split("결정: ", 1)[1]) for i, u in enumerate(x for x in units if x.kind == DECISION)]
                    reasons, topics = self._reader()(decs, utts)
                    if self.cfg.topics:
                        units += topic_units(topics, day, topic_of(mins))
                have = sorted(r[0] for r in self.conn.execute(
                    "SELECT embed_text FROM wherewe_rag_units WHERE workspace_id = %s AND meeting_id = %s AND embed_model = %s",
                    (OWN_WS[s], mid, self.emb.model_id)).fetchall())
                if have != sorted(u.embed_text for u in units):          # 단위 만드는 법이 바뀌면 다시 넣는다
                    index_meeting(self.conn, self.emb, OWN_WS[s], mid, day, units)
                    print(f"  색인: {m} 단위 {len(units)}개")
                    changed = True
                if self.cfg.reasons:
                    link_reasons(self.conn, OWN_WS[s], mid, reasons)
                talks.append((mid, utts))
            if self.cfg.reports:
                self._link(s, talks, changed)
            if self.cfg.supersede:
                self._supersede(s, changed)

    def _llm(self):
        from wherewe.team_api import make_llm
        return make_llm()

    def _aliaser(self):
        if self.aliaser is None:
            from wherewe.meeting_rag.links import AliasReader
            self.aliaser = AliasReader(*self._llm(), ALIAS_CACHE)
        return self.aliaser

    def _reader(self):
        if self.reader is None:
            from wherewe.meeting_rag.links import MeetingReader
            self.reader = MeetingReader(*self._llm(), READ_CACHE)
        return self.reader

    def _link(self, s, talks, changed):
        """할 일 ↔ 보고 발언 연결. 단위를 다시 넣었거나 지시문이 바뀌었으면 새로 만든다 (LLM 답은 캐시에서 꺼낸다)."""
        from wherewe.meeting_rag.index import link_reports
        from wherewe.meeting_rag.links import PROMPT_ID, ReportLinker
        have = self.conn.execute("SELECT count(*), count(*) FILTER (WHERE prompt_id <> %s) FROM wherewe_rag_links "
                                 "WHERE workspace_id = %s AND kind = 'report'", (PROMPT_ID, OWN_WS[s])).fetchone()
        if changed or have[0] == 0 or have[1] > 0:
            if self.linker is None:
                self.linker = ReportLinker(*self._llm(), LINK_CACHE)
            n = link_reports(self.conn, OWN_WS[s], talks, self.linker)
            print(f"  잇기: 시리즈 {s} 할 일 ↔ 보고 {n}개")

    def _supersede(self, s, changed):
        """결정 ↔ 바꾼 결정 연결 (v4). 단위를 다시 넣었거나 지시문이 바뀌었으면 새로 만든다 (LLM 답은 캐시에서 꺼낸다)."""
        from wherewe.meeting_rag.index import link_supersede
        from wherewe.meeting_rag.links import SUPERSEDE_PROMPT_ID, DecisionLinker
        have = self.conn.execute("SELECT count(*), count(*) FILTER (WHERE prompt_id <> %s) FROM wherewe_rag_links "
                                 "WHERE workspace_id = %s AND kind = 'supersede'", (SUPERSEDE_PROMPT_ID, OWN_WS[s])).fetchone()
        if changed or have[0] == 0 or have[1] > 0:
            if self.superseder is None:
                self.superseder = DecisionLinker(*self._llm(), SUPERSEDE_CACHE)
            n = link_supersede(self.conn, OWN_WS[s], self.meetings[s], self.superseder)
            print(f"  잇기: 시리즈 {s} 결정 ↔ 바꾼 결정 {n}개")

    def _refs(self, f):
        refs = set(f.source.get("utterances", []))
        for title, i in f.source.get("lines", []):
            refs.update(self.maps[f.meeting_id].get(title, [])[i:i + 1])
        return refs

    def __call__(self, question, series, k):
        from wherewe.meeting_rag.index import search
        rw, flags, meeting = (), None, None
        if self.rewriter and self.cfg.read:
            r = self.rewriter(question, self.topics[series] if self.cfg.read_topics else None)
            rw, flags, meeting = r.rewrites, r.flags, r.meeting
        elif self.rewriter:
            rw = self.rewriter(question)
        found = search(self.conn, self.emb, OWN_WS[series], self.meetings[series], question, k, self.cfg, rw, flags, meeting)
        return [Hit(self._refs(f), f.text, f.score, {"kind": f.kind, "why": f.why}) for f in found]


V4 = dict(rewrite=True, reports="status", reasons=2, topics=True, read="or", dedupe=True, record_todo=False, supersede=True)


def _own(name, rewrite=False, **kw):
    return type(f"Own_{name}".replace("-", "_"), (OwnRetriever,), {"name": name, "cfg_kwargs": kw, "rewrite": rewrite})


RETRIEVERS = {
    "team": TeamRetriever,
    # 아래는 기능을 하나씩 더한 순서. own 이 기본 설정 (wherewe/meeting_rag/index.py Config)
    "own-minutes": _own("own-minutes", talk=False, filters=False, kinds=False, recency=False),  # 회의록 단위만, 벡터만
    "own-base": _own("own-base", filters=False, kinds=False, recency=False),             # + 발언 단위 (앞 2줄·뒤 1줄 문맥)
    "own-filters": _own("own-filters", kinds=False, recency=False),                      # + 회의 순서·날짜·사람 조건
    "own-kinds": _own("own-kinds", recency=False),                                       # + 종류 가산·회의록 기록 우선
    "own": _own("own"),                                                                   # + 상태 질문 최근 가산 (기본)
    "own-merge2": _own("own-merge2", merge_gap=2, merge_max=2),                          # 비교용: 붙은 발언 2줄까지 합침
    "own-merge3": _own("own-merge3", merge_gap=2, merge_max=3),                          # 비교용: 3줄까지 합침
    "own-rw-all": _own("own-rw-all", rewrite=True, rewrite_all=True),                    # + 질문 다시 쓰기, 모든 질문에
    "own-rw": _own("own-rw", rewrite=True),                                              # + 질문 다시 쓰기, 이유·상태 질문 빼고
    "own-minutes-rw": _own("own-minutes-rw", rewrite=True, talk=False, filters=False, kinds=False, recency=False),
    # ── v3 (개발용 = v2 질문 전체). 빈 섹션 줄 거르기는 단위 만들기에 들어가서 위 own* 모두에 적용된다 ──
    "own-v3-rep": _own("own-v3-rep", rewrite=True, reports="status"),                    # + 할 일 ↔ 보고 (상태 질문)
    "own-v3-rep2": _own("own-v3-rep2", rewrite=True, reports="status_todo"),             # + 할 일 ↔ 보고 (상태·할 일 질문)
    "own-v3-mix1": _own("own-v3-mix1", rewrite=True, mix=1),                             # + 기록·발언 섞기 (각 1개 이상)
    "own-v3-mix2": _own("own-v3-mix2", rewrite=True, mix=2),                             # + 기록·발언 섞기 (각 2개 이상)
    "own-v3-rsn": _own("own-v3-rsn", rewrite=True, reports="status", reasons=2),         # 보고 + 결정 이유 (상위 결정 2개)
    "own-v3-top": _own("own-v3-top", rewrite=True, reports="status", topics=True),       # 보고 + 미결 주제 단위
    "own-v3-top-r": _own("own-v3-top-r", rewrite=True, reports="status", topics=True, topic_record=True),
    "own-v3-all": _own("own-v3-all", rewrite=True, reports="status", reasons=2, topics=True),
    "own-v3": _own("own-v3", rewrite=True, reports="status", reasons=2, topics=True),    # v3 본 설정 (= own-v3-all)
    # ── v4 (개발용 = v2 질문 전체 + v3 질문 전체). own-v3 에 하나씩 더한다 ──
    "own-v4-read": _own("own-v4-read", rewrite=True, reports="status", reasons=2, topics=True, read="llm"),   # + 질문 종류 LLM
    "own-v4-or": _own("own-v4-or", rewrite=True, reports="status", reasons=2, topics=True, read="or"),     # 질문 종류 규칙 OR LLM
    "own-v4-dd": _own("own-v4-dd", rewrite=True, reports="status", reasons=2, topics=True, read="or", dedupe=True),  # + 같은 할 일 한 자리
    "own-v4-avg": _own("own-v4-avg", rewrite=True, reports="status", reasons=2, topics=True, read="or", dedupe=True,
                       fuse="avg"),                                                                             # + 다시 쓰기 평균
    "own-v4-rec": _own("own-v4-rec", rewrite=True, reports="status", reasons=2, topics=True, read="or", dedupe=True,
                       record_todo=False),                                                                      # + 기록 우선은 결정에만
    "own-v4-sup": _own("own-v4-sup", rewrite=True, reports="status", reasons=2, topics=True, read="or", dedupe=True,
                       supersede=True),                                                                         # + 바뀐 결정 잇기
    "own-v4": _own("own-v4", rewrite=True, reports="status", reasons=2, topics=True, read="or", dedupe=True,
                   record_todo=False, supersede=True),                                                          # v4 본 설정
    # ── v5 (개발용 = v2 + v3 + v4 질문 전체). own-v4 에 하나씩 더한다 ──
    "own-v5": _own("own-v5", **V4, reason_top=True),
    # ── v6 (개발용 = v2·v3·v4·v5 질문 전체, docs/SERIES_F_EVAL.md 3절). own-v5 에 다른 이름 하나만 더한다 ──
    "own-v6": _own("own-v6", **V4, reason_top=True, aliases=True),            # v5 본 설정 (= own-v5-rtop): v4 + 이유 발언 맨 위
    "own-v5-meta": _own("own-v5-meta", **V4, todo_meta=False),                                   # + 할 일 임베딩 글에서 담당·기한 빼기
    "own-v5-tr": _own("own-v5-tr", **V4, todo_record_only=True),                                  # + 할 일 질문이면 기록 가산은 할 일에만
    "own-v5-r3": _own("own-v5-r3", **{**V4, "reasons": 3}),                                       # + 이유를 붙일 결정 3개
    "own-v5-r5": _own("own-v5-r5", **{**V4, "reasons": 5}),                                       # + 이유를 붙일 결정 5개
    "own-v5-tp-talk": _own("own-v5-tp-talk", **V4, embed_topic="talk"),                          # + 회의 주제 머리말은 발언에만
    "own-v5-tp-none": _own("own-v5-tp-none", **V4, embed_topic="none"),                          # + 회의 주제 머리말 안 붙임
    "own-v5-rtop": _own("own-v5-rtop", **V4, reason_top=True),                                    # + 이유 발언을 맨 위에 (결정 2개)
    "own-v5-tp-notodo": _own("own-v5-tp-notodo", **V4, embed_topic="notodo"),                    # + 회의 주제 머리말을 할 일에서만 뺌
    "own-v5-rt-nt": _own("own-v5-rt-nt", **V4, reason_top=True, embed_topic="notodo"),           # 이유 맨 위 + 할 일 머리말 주제 뺌
    "own-v5-qr3": _own("own-v5-qr3", **V4, reason_top=True, read_topics=True),                   # 이유 맨 위 + 질문 읽기에 회의 목록
    "own-v5-qr3m": _own("own-v5-qr3m", **V4, reason_top=True, read_topics=True, read_meeting=True),   # + 고른 회의를 조건으로
    "own-v5-qr3m-nt": _own("own-v5-qr3m-nt", **V4, reason_top=True, read_topics=True, read_meeting=True,
                           embed_topic="notodo"),                                                 # + 할 일 머리말 주제 뺌
    "own-v5-rtop1": _own("own-v5-rtop1", **{**V4, "reasons": 1}, reason_top=True),               # + 이유 발언을 맨 위에 (결정 1개)
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--retriever", required=True, choices=sorted(RETRIEVERS))
    ap.add_argument("--set", default="v2", choices=sorted(QUESTION_SETS), help="질문 세트")
    ap.add_argument("--split", required=True, choices=["dev", "final", "all"], help="all = 세트 전체 (v3 개발용은 v2 all)")
    ap.add_argument("--force", action="store_true", help="final 을 다시 돌린다 (기준상 쓰지 않는다)")
    ap.add_argument("--rw-sample", type=int, default=0, help="질문 다시 쓰기 표본 번호 (0 이 기본 캐시)")
    a = ap.parse_args()
    global REWRITE_SAMPLE
    REWRITE_SAMPLE = a.rw_sample

    doc = json.load(open(SYN / QUESTION_SETS[a.set], encoding="utf-8"))
    qs = [q for q in doc["questions"] if a.split == "all" or q["split"] == a.split]
    if a.set != "v2" and a.split == "final" and doc.get("status") != "confirmed":
        sys.exit(f"{a.set} 질문이 아직 확정되지 않았다 (status confirmed 가 아님)")
    stem = ("" if a.set == "v2" else f"{a.set}-") + a.split
    out = ROOT / "out/retrieval" / a.retriever / (f"{stem}.json" if not a.rw_sample else f"{stem}.s{a.rw_sample}.json")
    if a.split == "final" and out.exists() and not a.force:
        sys.exit(f"final 결과가 이미 있음: {out} (기준상 방식마다 한 번만 돌린다)")

    keys = key_utterances()
    retr = RETRIEVERS[a.retriever]()
    rows, t0 = [], time.time()
    for q in qs:
        rows.append(score_question(q, retr(q["question"], q["series"], KMAX), keys))
    took = time.time() - t0
    summ = summarize(rows)
    rw = getattr(retr, "rewriter", None)
    cost = None
    if rw is not None:
        PRICE_IN, PRICE_OUT = 0.10, 0.50          # gpt-6-luna, 100만 토큰당 달러 (eval/ask_compare.py 와 같음)
        cost = {"calls": rw.calls, "input_tokens": rw.input_tokens, "output_tokens": rw.output_tokens,
                "usd": round((rw.input_tokens * PRICE_IN + rw.output_tokens * PRICE_OUT) / 1e6, 6),
                "note": "이번 실행에서 새로 부른 것만. 캐시에서 꺼낸 질문은 0"}
    idx = [x for x in (getattr(retr, "linker", None), getattr(retr, "reader", None), getattr(retr, "superseder", None),
                       getattr(retr, "aliaser", None)) if x is not None]
    index_cost = None
    if idx:
        ti, to = sum(x.input_tokens for x in idx), sum(x.output_tokens for x in idx)
        index_cost = {"calls": sum(x.calls for x in idx), "input_tokens": ti, "output_tokens": to,
                      "usd": round((ti * 0.10 + to * 0.50) / 1e6, 6), "note": "색인할 때 보고 잇기·회의 읽기. 캐시에서 꺼낸 회의는 0"}

    out.parent.mkdir(parents=True, exist_ok=True)
    json.dump({"retriever": a.retriever, "split": a.split, "questions_version": doc["version"],
               "questions_status": doc["status"], "ran_at": time.strftime("%Y-%m-%d %H:%M:%S"),
               "seconds_per_question": round(took / len(qs), 3), "rewrite_cost": cost, "index_cost": index_cost, "summary": summ, "rows": rows},
              open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    names = doc["categories"]
    print(f"\n[{a.retriever} · {a.set} {a.split} · 질문 {len(qs)}개 · 질문당 {took / len(qs):.2f}초]")
    for cat in "POMVWN":
        s = summ.get(cat)
        if not s:
            continue
        n = s["n"]
        if cat in "POW":
            body = f"hit@1 {s['hit1']}/{n}  hit@5 {s['hit5']}/{n}  MRR {s['mrr']:.3f}"
        elif cat == "M":
            body = f"recall@10 {s['recall10']:.2f}  모두@10 {s['all10']}/{n}"
        elif cat == "V":
            body = f"최신@5 {s['latest5']}/{n}  최신 먼저 {s['latest_first']}/{n}"
        else:
            body = f"1등 점수 평균 {s['top1_mean']} (답 있는 질문 {summ['_answerable_top1_mean']})"
        print(f"  {cat} {names[cat]:<8} {body}   상위5 글자 {s['chars5']}")
    if index_cost:
        print(f"  색인 LLM: 새 호출 {index_cost['calls']}번, 토큰 {index_cost['input_tokens']}/{index_cost['output_tokens']}, 약 ${index_cost['usd']:.4f}")
    if cost:
        print(f"  질문 다시 쓰기: 새 호출 {cost['calls']}번, 토큰 {cost['input_tokens']}/{cost['output_tokens']}, 약 ${cost['usd']:.4f}")
    print(f"→ {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
