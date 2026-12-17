"""search_past_minutes 의 실제 검색. 팀의 pgvector 검색(rag.search)을 그대로 쓴다.
범위: 같은 시리즈(A끼리, B끼리)에서 지금 회의보다 앞선 회의록만. 미래 회의록은 못 본다.
기본은 벡터만 (wherewe/docs/RETRIEVAL_EXPERIMENTS.md: 하이브리드·리랭크와 차이가 작아 단순한 쪽).
"""
import json, os, pathlib, re

ROOT = pathlib.Path(__file__).resolve().parents[2]
SYN = ROOT / "wherewe/data/synthetic"
ORDER = ["A1", "A2", "A3", "A4", "A5", "A6", "B1", "B2", "B3", "B4", "C1", "C2", "C3", "C4", "D1", "D2", "D3", "D4", "E1", "E2", "E3", "E4",
         "F1", "F2", "F3", "F4", "G1", "G2", "G3", "G4", "H1", "H2", "H3", "H4"]
WS = 1


def earlier_docs(meeting):
    ids = {m: json.load(open(SYN / "minutes" / f"{m}.minutes.json", encoding="utf-8"))["meetingId"] for m in ORDER}
    return [ids[m] for m in ORDER[:ORDER.index(meeting)] if m[0] == meeting[0]]


def _dates():
    """회의록 문서 번호 → 회의 날짜. 같은 항목이 여러 회의에 있을 때 최근 것을 고르는 근거가 된다."""
    out = {}
    for m in ORDER:
        mins = json.load(open(SYN / "minutes" / f"{m}.minutes.json", encoding="utf-8"))
        lab = json.load(open(SYN / f"{m}.labels.json", encoding="utf-8"))
        out[mins["meetingId"]] = f"({lab['meeting']['date']})"
    return out


def make_search_fn(meeting, conn=None, embedder=None):
    """검색 함수 search(query, k) -> [{doc, title, text, score}]. 앞선 회의록이 없으면 항상 빈 목록."""
    docs = earlier_docs(meeting)
    if not docs:
        return lambda q, k: []
    if os.environ.get("WHEREWE_OFFLINE_SEARCH"):         # 점검용: DB 없이 글자 2개 겹침으로 찾는다 (실제 평가에는 쓰지 않는다)
        return _offline(meeting)
    from wherewe.team_api import connect, search_minutes
    from wherewe.team_api import embedder as make_embedder
    if conn is None:
        conn = connect()
    if embedder is None:
        embedder = make_embedder(threads=2)

    dates = _dates()

    def fn(query, k=5):
        hits = search_minutes(conn, embedder, WS, docs, query, max(1, min(k, 10)))
        return [{"doc": h.doc_id, "title": f"{h.title} {dates.get(h.doc_id, '')}".strip(), "text": h.content, "score": round(h.score, 3)} for h in hits]
    return fn


def _offline(meeting):
    from rag.loaders.minutes import section_lines
    rows = []
    for m in [m for m in ORDER[:ORDER.index(meeting)] if m[0] == meeting[0]]:
        mins = json.load(open(SYN / "minutes" / f"{m}.minutes.json", encoding="utf-8"))
        for sec in mins["sections"]:
            rows += [(mins["meetingId"], f"{m} 회의록 ({json.load(open(SYN / f'{m}.labels.json', encoding='utf-8'))['meeting']['date']})", t) for t in section_lines(sec["content"])]

    def grams(t):
        out = set()
        for w in re.findall(r"[0-9A-Za-z가-힣]+", t.lower()):
            out |= {w} if len(w) == 1 else {w[i:i + 2] for i in range(len(w) - 1)}
        return out

    def fn(query, k=5):
        q = grams(query)
        sc = sorted(((len(q & grams(t)) / (len(q) or 1), d, ti, t) for d, ti, t in rows), reverse=True)[:k]
        return [{"doc": d, "title": ti, "text": t, "score": round(s, 3)} for s, d, ti, t in sc]
    return fn
