"""검색 평가 v2. 기준: wherewe/docs/RETRIEVAL_EVAL.md (고정). LLM 을 부르지 않는다.

  python wherewe/eval/retrieval_eval.py --retriever team --split dev
  python wherewe/eval/retrieval_eval.py --retriever team --split final     # 최종은 방식마다 한 번만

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

OWN_WS = {"A": 101, "B": 102}        # 시리즈마다 워크스페이스 하나 (팀 기준점의 WS 와 따로)


REWRITE_CACHE = ROOT / "wherewe/eval/cache/query_rewrite.json"     # 저장소에 올린다 (다시 돌려도 돈이 안 들고 결과가 같게)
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
            from wherewe.meeting_rag.rewrite import QueryRewriter
            from wherewe.team_api import make_llm
            llm, tmo = make_llm()
            cache = REWRITE_CACHE if not REWRITE_SAMPLE else REWRITE_CACHE.with_suffix(f".s{REWRITE_SAMPLE}.json")
            self.rewriter = QueryRewriter(llm, tmo, cache)
        self.meetings, self.maps = {}, {}
        for s, ms in SERIES.items():
            for m in ms:
                mins = json.load(open(SYN / "minutes" / f"{m}.minutes.json", encoding="utf-8"))
                mp = json.load(open(SYN / "minutes" / f"{m}.minutes.map.json", encoding="utf-8"))
                utts = [json.loads(line) for line in open(SYN / f"{m}.script.jsonl", encoding="utf-8")]
                mid, day = mins["meetingId"], datetime.fromisoformat(mins["meetingStartAt"]).date()
                self.meetings.setdefault(s, []).append(mid)
                self.maps[mid] = mp["lines"]
                units = meeting_units(mins, utts, day)
                have = sorted(r[0] for r in self.conn.execute(
                    "SELECT embed_text FROM wherewe_rag_units WHERE workspace_id = %s AND meeting_id = %s AND embed_model = %s",
                    (OWN_WS[s], mid, self.emb.model_id)).fetchall())
                if have != sorted(u.embed_text for u in units):          # 단위 만드는 법이 바뀌면 다시 넣는다
                    index_meeting(self.conn, self.emb, OWN_WS[s], mid, day, units)
                    print(f"  색인: {m} 단위 {len(units)}개")

    def _refs(self, f):
        refs = set(f.source.get("utterances", []))
        for title, i in f.source.get("lines", []):
            refs.update(self.maps[f.meeting_id].get(title, [])[i:i + 1])
        return refs

    def __call__(self, question, series, k):
        from wherewe.meeting_rag.index import search
        rw = self.rewriter(question) if self.rewriter else ()
        found = search(self.conn, self.emb, OWN_WS[series], self.meetings[series], question, k, self.cfg, rw)
        return [Hit(self._refs(f), f.text, f.score, {"kind": f.kind, "why": f.why}) for f in found]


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
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--retriever", required=True, choices=sorted(RETRIEVERS))
    ap.add_argument("--split", required=True, choices=["dev", "final"])
    ap.add_argument("--force", action="store_true", help="final 을 다시 돌린다 (기준상 쓰지 않는다)")
    ap.add_argument("--rw-sample", type=int, default=0, help="질문 다시 쓰기 표본 번호 (0 이 기본 캐시)")
    a = ap.parse_args()
    global REWRITE_SAMPLE
    REWRITE_SAMPLE = a.rw_sample

    doc = json.load(open(SYN / "questions_retrieval.json", encoding="utf-8"))
    qs = [q for q in doc["questions"] if q["split"] == a.split]
    out = ROOT / "out/retrieval" / a.retriever / (f"{a.split}.json" if not a.rw_sample else f"{a.split}.s{a.rw_sample}.json")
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

    out.parent.mkdir(parents=True, exist_ok=True)
    json.dump({"retriever": a.retriever, "split": a.split, "questions_version": doc["version"],
               "questions_status": doc["status"], "ran_at": time.strftime("%Y-%m-%d %H:%M:%S"),
               "seconds_per_question": round(took / len(qs), 3), "rewrite_cost": cost, "summary": summ, "rows": rows},
              open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    names = doc["categories"]
    print(f"\n[{a.retriever} · {a.split} · 질문 {len(qs)}개 · 질문당 {took / len(qs):.2f}초]")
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
    if cost:
        print(f"  질문 다시 쓰기: 새 호출 {cost['calls']}번, 토큰 {cost['input_tokens']}/{cost['output_tokens']}, 약 ${cost['usd']:.4f}")
    print(f"→ {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
