"""가상 회의록 10개를 팀 RAG DB에 넣고, 벡터 검색만으로 기준점을 잰다. (LLM 호출 없음, 돈 안 듦)

실행 (저장소 맨 위 폴더 ~/wherewe-ai 에서):
  set -a; . rag/.env; set +a
  python wherewe/data/tools/baseline_vector.py              # 넣기 + 재기 (기본 질문 + 개발용 추가 질문)
  python wherewe/data/tools/baseline_vector.py --skip-ingest  # 이미 넣었으면 재기만
  python wherewe/data/tools/baseline_vector.py --dry-run    # DB·모델 없이 정답 줄 매핑만 확인

지표: hit@1(1등이 정답), hit@5, MRR(정답이 처음 나온 순위의 역수 평균. 20위 밖이면 0)
두 세트를 따로 보고한다 (섞은 평균 없음)
  기본: questions.json 의 지난 회의록 질문 25개, 검색 범위 = 질문한 회의 이전 회의들
  추가: questions_dev_extra.json 26개 (개발용 전용), 검색 범위 = 10개 전체

정답 기준: 질문의 gold_evidence(발언 번호) 중 '질문한 회의가 아닌 지난 회의' 발언을 근거로 가진
결정·할 일을 찾고, 그 항목이 적힌 회의록 줄이 상위 5개 안에 있으면 맞은 것.
"""
import argparse, json, sys
from pathlib import Path

HERE = Path(__file__).resolve()
SYN = HERE.parents[1] / "synthetic"
ROOT = HERE.parents[3]
sys.path.insert(0, str(ROOT))
WS = 1
ORDER = ["A1", "A2", "A3", "A4", "A5", "A6", "B1", "B2", "B3", "B4"]


def flat(ev):
    if isinstance(ev, dict):
        return [u for v in ev.values() for u in v]
    return list(ev or [])


def load_meeting(m):
    mins = json.load(open(SYN / "minutes" / f"{m}.minutes.json"))
    mp = json.load(open(SYN / "minutes" / f"{m}.minutes.map.json"))
    lab = json.load(open(SYN / f"{m}.labels.json"))
    ev = {}
    for d in lab["decisions"] + lab["action_items"]:
        ev[d["id"]] = set(flat(d["evidence"]))
    for c in lab.get("carry_in", []):
        ev.setdefault(c["item"], set()).update(flat(c["evidence"]))
    return mins, mp, ev


def build_gold():
    """(meetingId, 줄 글) -> 항목 번호들, 항목 번호 -> 근거 발언"""
    from rag.loaders.minutes import section_lines
    line_items, item_ev = {}, {}
    for m in ORDER:
        mins, mp, ev = load_meeting(m)
        item_ev[m] = ev
        for sec in mins["sections"]:
            lines = section_lines(sec["content"])
            ids = mp["lines"].get(sec["title"], [])
            for i, text in enumerate(lines):
                line_items[(mins["meetingId"], text)] = (m, ids[i:i + 1])
    return line_items, item_ev


def questions():
    qs = json.load(open(SYN / "questions.json"))["questions"]
    out = []
    for q in qs:
        if q["type"] not in ("past_minutes", "both"):
            continue
        past = [u for u in q["gold_evidence"] if not u.startswith(q["asked_in"] + "-")]
        if past:
            out.append((q, past))
    return out


def gold_items(past, item_ev):
    g = set()
    for u in past:
        m = u.split("-")[0]
        for it, evs in item_ev[m].items():
            if u in evs:
                g.add((m, it))
    return g


def past_docs(asked_in):
    meeting_ids = {m: json.load(open(SYN / "minutes" / f"{m}.minutes.json"))["meetingId"] for m in ORDER}
    return sorted(meeting_ids[m] for m in ORDER[:ORDER.index(asked_in)] if m[0] == asked_in[0])


from collections import namedtuple
import math, re

Hit = namedtuple("Hit", "doc_id title content")


def tokens(text):
    """한국어용 글자 2개씩 자르기. 형태소 분석기 없이도 '회비를/회비는' 같은 변형이 겹친다."""
    out = []
    for w in re.findall(r"[0-9A-Za-z가-힣]+", text.lower()):
        out += [w] if len(w) == 1 else [w[i:i + 2] for i in range(len(w) - 1)]
    return out


class BM25:
    """작은 말뭉치용 BM25 (k1=1.5, b=0.75). 줄이 수백 개 수준이라 메모리에서 계산한다."""

    def __init__(self, docs, k1=1.5, b=0.75):
        self.docs, self.k1, self.b = docs, k1, b          # docs: [(doc_id, title, content, text_for_index)]
        self.tf = [self._count(tokens(d[3])) for d in docs]
        self.len = [sum(t.values()) for t in self.tf]
        self.avg = sum(self.len) / len(docs)
        df = {}
        for t in self.tf:
            for w in t:
                df[w] = df.get(w, 0) + 1
        n = len(docs)
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in df.items()}

    @staticmethod
    def _count(ts):
        c = {}
        for t in ts:
            c[t] = c.get(t, 0) + 1
        return c

    def search(self, query, doc_ids, k):
        q = set(tokens(query))
        scored = []
        for d, tf, ln in zip(self.docs, self.tf, self.len):
            if d[0] not in doc_ids:
                continue
            sc = sum(self.idf.get(w, 0) * tf[w] * (self.k1 + 1) / (tf[w] + self.k1 * (1 - self.b + self.b * ln / self.avg))
                     for w in q if w in tf)
            if sc > 0:
                scored.append((sc, d))
        scored.sort(key=lambda x: -x[0])
        return [Hit(d[0], d[1], d[2]) for _, d in scored[:k]]


def build_bm25():
    from rag.loaders.minutes import load_minutes
    docs = []
    for m in ORDER:
        mins = json.load(open(SYN / "minutes" / f"{m}.minutes.json"))
        for p in load_minutes(mins).pieces:
            docs.append((mins["meetingId"], f"{m} 회의록", p.content, f"{p.context or ''} {p.content}"))
    return BM25(docs)


def rrf(lists, k, c=60):
    """여러 검색 결과를 순위만으로 합친다 (Reciprocal Rank Fusion). 점수 단위가 달라도 섞을 수 있다."""
    score, keep = {}, {}
    for hits in lists:
        for r, h in enumerate(hits, 1):
            key = (h.doc_id, h.content)
            score[key] = score.get(key, 0) + 1 / (c + r)
            keep[key] = Hit(h.doc_id, h.title, h.content)
    return [keep[x] for x in sorted(score, key=lambda x: -score[x])[:k]]


def make_retrievers(conn, emb, bm25):
    def vector(q, docs, k):
        if conn is None:
            return None
        from rag.search import search
        return search(conn, emb, WS, docs, q, k)

    def bm(q, docs, k):
        return bm25.search(q, set(docs), k)

    def hybrid(q, docs, k):
        v = vector(q, docs, 20)
        return None if v is None else rrf([v, bm(q, docs, 20)], k)

    return {"vector": vector, "bm25": bm, "hybrid": hybrid}


def evaluate(name, rows, line_items, fn, kmax=20):
    """rows: (id, category, question, gold_item_ids, docs)"""
    stats = {}
    misses = []
    for qid, cat, text, gold, docs in rows:
        hits = fn(text, docs, kmax)
        rank = None
        for r, h in enumerate(hits, 1):
            _, ids = line_items.get((h.doc_id, h.content), (None, []))
            if any(i in gold for i in ids):
                rank = r
                break
        for key in dict.fromkeys(["전체", cat]):          # 같은 이름이면 한 번만 센다
            st = stats.setdefault(key, [0, 0, 0, 0.0])
            st[0] += 1
            st[1] += rank == 1
            st[2] += rank is not None and rank <= 5
            st[3] += 1 / rank if rank else 0
        if rank is None or rank > 1:
            misses.append((qid, text, rank, [h.content[:28] for h in hits[:3]]))
    print(f"\n[{name}]")
    for key, (n, h1, h5, rr) in stats.items():
        print(f"  {key:<10} hit@1 {h1}/{n}   hit@5 {h5}/{n}   MRR {rr / n:.3f}")
    if misses:
        print("  1등이 아닌 질문 (번호, 질문, 정답 순위, 1~3등 줄):")
        for m in misses:
            print("   ", m)


REWRITE_SYSTEM = (
    "너는 회의록 검색을 돕는다. 사용자의 질문을 보고, 그 답이 적혀 있을 회의록 한 줄을 상상해서 짧게 써라. "
    "질문에 나온 말의 다른 표현(동의어)도 함께 써라. 예: 참석=출석, 참가비=회비, 사용자층=타깃. "
    "답을 지어내지 마라. 숫자·이름·날짜는 질문에 있는 것만 써라. 한 줄, 80자 안쪽으로만 답해라."
)


import hashlib
PROMPT_ID = hashlib.sha1(REWRITE_SYSTEM.encode("utf-8")).hexdigest()[:8]     # 프롬프트를 바꾸면 저장된 답을 안 쓴다


def demote_overview(fn):
    """'주제:'·'일시:' 개요 줄을 같은 결과 안에서 맨 뒤로 보낸다 (나머지 순서는 그대로)."""
    def wrapped(q, docs, k):
        hits = fn(q, docs, 20)
        keep = [h for h in hits if not h.content.startswith(("주제:", "일시:"))]
        tail = [h for h in hits if h.content.startswith(("주제:", "일시:"))]
        return (keep + tail)[:k]
    return wrapped


class Rewriter:
    """질문을 회의록 말투로 다시 쓴다 (OpenAI). 결과는 파일에 저장해서 다시 돌려도 돈이 안 든다."""

    def __init__(self, llm, timeout_s, cache_path, max_calls):
        self.llm, self.timeout_s, self.max_calls = llm, timeout_s, max_calls
        self.path = cache_path
        raw = json.load(open(cache_path)) if cache_path.exists() else {}
        self.cache = {}
        for k, v in raw.items():                          # 프롬프트 표시가 없는 옛 키는 지금 프롬프트로 만든 것으로 본다
            if "@@" not in k.split("|", 1)[0]:
                model, q = k.split("|", 1)
                k = f"{model}@@{PROMPT_ID}|{q}"
            self.cache[k] = v
        self.calls = self.tin = self.tout = 0

    def __call__(self, q):
        key = f"{self.llm.model}@@{PROMPT_ID}|{q}"
        if key not in self.cache:
            if self.calls >= self.max_calls:
                raise SystemExit(f"호출 상한 {self.max_calls}번에 도달해서 멈춤 (--max-calls 로 바꿈)")
            r = self.llm.generate(REWRITE_SYSTEM, q, self.timeout_s)
            self.calls += 1
            self.tin += r.input_tokens or 0
            self.tout += r.output_tokens or 0
            self.cache[key] = r.text.strip().splitlines()[0]
            json.dump(self.cache, open(self.path, "w"), ensure_ascii=False, indent=1)
        return self.cache[key]


class Reranker:
    """질문-줄 쌍을 같이 읽고 점수를 다시 매기는 모델 (로컬, 무료). 처음엔 모델을 내려받는다."""

    def __init__(self, name):
        from sentence_transformers import CrossEncoder
        self.model = CrossEncoder(name, max_length=256)

    def rank(self, query, hits, k):
        if not hits:
            return []
        scores = self.model.predict([(query, h.content) for h in hits], show_progress_bar=False)
        order = sorted(range(len(hits)), key=lambda i: -float(scores[i]))
        return [hits[i] for i in order][:k]


def with_rerank(fn, rr, pool=20):
    """fn 이 뽑은 상위 pool 개를 원래 질문으로 다시 정렬한다."""
    def wrapped(q, docs, k):
        return rr.rank(q, fn(q, docs, pool), k)
    return wrapped


def with_rewrite(fn, rw):
    """원래 질문과 다시 쓴 질문으로 각각 찾아서 순위로 합친다."""
    def wrapped(q, docs, k):
        return rrf([fn(q, docs, 20), fn(rw(q), docs, 20)], k)
    return wrapped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--skip-ingest", action="store_true")
    ap.add_argument("--demote-overview", action="store_true", help="개요 줄 순위 낮추기 시험 (돈 안 듦, 추가 26개만)")
    ap.add_argument("--rewrite", action="store_true", help="질문 다시 쓰기 시험 (OpenAI 호출, 추가 26개만, 돈 듦)")
    ap.add_argument("--rerank", action="store_true", help="리랭커 시험 (로컬 모델, 돈 안 듦, 추가 26개만)")
    ap.add_argument("--reranker-model", default="BAAI/bge-reranker-v2-m3")
    ap.add_argument("--max-calls", type=int, default=30)
    ap.add_argument("--offline", action="store_true", help="DB·모델 없이 BM25만 (이 스크립트 점검용)")
    a = ap.parse_args()
    line_items, item_ev = build_gold()
    qs = questions()
    base = []
    for q, past in qs:
        g = {i for _, i in gold_items(past, item_ev)}
        if g:
            base.append((q["id"], "전체", q["question"], g, past_docs(q["asked_in"])))
    extra_doc = json.load(open(SYN / "questions_dev_extra.json"))
    cats = extra_doc["categories"]
    all_docs = sorted(json.load(open(SYN / "minutes" / f"{m}.minutes.json"))["meetingId"] for m in ORDER)
    extra = [(q["id"], cats[q["category"]], q["question"], set(q["gold_items"]), all_docs)
             for q in extra_doc["questions"]]
    known = {i for (_, ids) in line_items.values() for i in ids}
    bad = [q[0] for q in extra if not q[3] <= known]
    if bad:
        sys.exit(f"정답 항목 번호가 회의록에 없음: {bad}")
    print(f"기본 {len(base)}개, 추가 {len(extra)}개")
    if a.dry_run:
        return

    bm25 = build_bm25()
    conn = emb = None
    if not a.offline:
        from rag.chunking import split_pieces
        from rag.db import connect
        from rag.embedding import E5Embedder
        from rag.config import CHUNK_TOKENS
        from rag.loaders.minutes import load_minutes
        from rag.store import DocumentMeta, register, store

        conn = connect()
        emb = E5Embedder(threads=2)
        if not a.skip_ingest:
            for m in ORDER:
                mins = json.load(open(SYN / "minutes" / f"{m}.minutes.json"))
                doc = mins["meetingId"]
                register(conn, DocumentMeta(doc, "1", WS, "minutes", f"{m} 회의록"))
                chunks = split_pieces(load_minutes(mins).pieces, emb.passage_tokens, min(CHUNK_TOKENS, emb.max_tokens))
                n = store(conn, doc, "1", chunks, emb.embed_passages([c.embed_text for c in chunks]), emb.model_id)
                print(f"  {m} (docId {doc}): 조각 {n}개 저장")
    fns = make_retrievers(conn, emb, bm25)
    for rname, fn in fns.items():
        if conn is None and rname != "bm25":
            continue
        evaluate(f"{rname} · 기본(25)", base, line_items, fn)
        evaluate(f"{rname} · 개발용 추가(26, 범위=전체)", extra, line_items, fn)

    # 개선 시험은 개발용 추가 26개로만 한다 (기본 25개에는 최종 평가용 질문이 섞여 있음)
    tests = {}
    if a.demote_overview:
        for rname in ("vector", "hybrid"):
            if rname in fns and (conn is not None or rname == "bm25"):
                tests[f"{rname}+개요내림"] = demote_overview(fns[rname])
    rw = None
    if a.rewrite:
        import os
        from rag.llm import make_llm
        llm, timeout_s = make_llm(dict(os.environ))
        if llm.name == "fake":
            sys.exit("RAG_LLM_PROVIDER=openai 와 RAG_LLM_MODEL, OPENAI_API_KEY 가 필요함 (rag/.env)")
        rw = Rewriter(llm, timeout_s, HERE.parent / ".rewrite_cache.json", a.max_calls)
        print(f"\n질문 다시 쓰기: {llm.name} / {llm.model}, 호출 상한 {a.max_calls}번")
        for rname in ("vector", "hybrid"):
            tests[f"{rname}+다시쓰기"] = with_rewrite(fns[rname], rw)
    if a.rerank:
        if conn is None:
            sys.exit("--rerank 에는 DB 연결이 필요함 (--offline 과 같이 쓸 수 없음)")
        rr = Reranker(a.reranker_model)
        print(f"\n리랭커: {a.reranker_model}")
        tests["vector+리랭크"] = with_rerank(fns["vector"], rr)
        tests["hybrid+리랭크"] = with_rerank(fns["hybrid"], rr)
        if rw is not None:                                 # 다시 쓰기 결과는 저장돼 있어서 추가 호출이 없다
            tests["hybrid+다시쓰기+리랭크"] = with_rerank(with_rewrite(fns["hybrid"], rw), rr)
            tests["vector+다시쓰기+리랭크"] = with_rerank(with_rewrite(fns["vector"], rw), rr)
    for tname, fn in tests.items():
        evaluate(f"{tname} · 개발용 추가(26, 범위=전체)", extra, line_items, fn)
    if a.rewrite:
        print(f"\n호출 {rw.calls}번 (저장된 답은 재사용), 토큰 입력 {rw.tin} / 출력 {rw.tout}")
        print("다시 쓴 질문 예:")
        for k_, v in list(rw.cache.items())[:5]:
            print("  ", k_.split("|", 1)[1], "→", v)


if __name__ == "__main__":
    main()
