"""wherewe_rag_units 에 넣고 찾는다. 임베딩 모델은 팀 것(e5)을 쓴다 (wherewe/team_api.py).

검색 순서
  1. 범위(회의 목록) 안에서 벡터로 후보를 넉넉히 뽑는다
  2. 질문에 회의 순서·날짜·사람이 있으면, 그 조건에 맞는 단위를 후보에 더한다
  3. 점수 = 코사인 유사도 + 조건 맞춤 가산 + 종류 가산 + (상태 질문이면) 최근 회의 가산
설정(Config)으로 2·3 의 각 부분을 끄고 켤 수 있다. 단계별 효과는 docs/RETRIEVAL_EXPERIMENTS.md 에 적는다.
"""
import json
from dataclasses import dataclass, field
from datetime import date

from .query import parse
from .units import DECISION, TALK, TODO, Unit

POOL = 60          # 벡터 후보 수
FILTER_POOL = 200  # 조건 후보 수 상한


@dataclass(frozen=True)
class Config:
    talk: bool = True            # 발언 단위도 찾는다 (끄면 회의록 단위만)
    filters: bool = True         # 회의 순서·날짜·사람 조건
    kinds: bool = True           # 할 일·이유 질문에 맞는 종류를 올리고, 그 밖의 질문은 회의록 기록을 발언보다 앞에 둔다
    recency: bool = True         # 상태 질문이면 질문과 가까운 후보 안에서 나중 회의를 올린다
    filter_bonus: float = 0.2
    kind_bonus: float = 0.05
    record_bonus: float = 0.08   # 이유·상태 질문이 아니면 결정·할 일 단위에 더한다
    recency_bonus: float = 0.1
    recency_band: float = 0.06   # 1등 유사도에서 이만큼 안쪽인 후보만 최근 가산을 받는다
    merge_gap: int = 0           # 같은 회의에서 순번 차이가 이 안쪽인 발언 결과는 한 덩어리로 합친다. 기본은 안 합침
                                 # (합치면 이유·최신 질문이 좋아지지만 결과 글이 팀의 3배를 넘는다. docs/RETRIEVAL_EXPERIMENTS.md)
    merge_max: int = 3           # 한 덩어리에 담는 발언 수 상한. 넘치면 따로 둔다 (대화 전체가 한 덩어리가 되는 것을 막는다)
    rewrite_all: bool = False    # 다시 쓴 질문을 모든 질문에 쓴다. 기본은 이유·상태 질문에는 쓰지 않는다
                                 # (그런 질문은 "왜", "결국 어떻게 됐어" 같은 원래 말투가 단서라 다시 쓰면 흐려진다)


@dataclass
class Found:
    id: int
    meeting_id: int
    meeting_date: date
    kind: str
    text: str
    owner: str | None
    due: date | None
    speaker: str | None
    source: dict
    sim: float
    score: float = 0.0
    why: list = field(default_factory=list)


def index_meeting(conn, emb, workspace_id: int, meeting_id: int, day: date, units: list[Unit]) -> int:
    """회의 하나의 단위를 통째로 바꿔 넣는다. 넣은 수."""
    vecs = emb.embed_passages([u.embed_text for u in units]) if units else []
    with conn.transaction():
        conn.execute("DELETE FROM wherewe_rag_units WHERE workspace_id = %s AND meeting_id = %s", (workspace_id, meeting_id))
        with conn.cursor() as cur:
            cur.executemany(
                """INSERT INTO wherewe_rag_units (workspace_id, meeting_id, meeting_date, kind, text, embed_text,
                       owner, due, is_open, speaker, source, embed_model, embedding)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::vector)""",
                [(workspace_id, meeting_id, day, u.kind, u.text, u.embed_text, u.owner, u.due, u.is_open, u.speaker,
                  json.dumps(u.source, ensure_ascii=False), emb.model_id, _vec(v)) for u, v in zip(units, vecs)])
    return len(units)


def _vec(v) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


def _rows(conn, where: str, params: dict, limit: int):
    """유사도는 질문 벡터들(q0, q1, ...) 중 가장 가까운 쪽. 다시 쓴 질문이 없으면 q0 하나."""
    nq = sum(1 for key in params if key.startswith("q") and key[1:].isdigit())
    sim = "GREATEST(" + ", ".join(f"1 - (embedding <=> %(q{i})s::vector)" for i in range(nq)) + ")"
    sql = (f"SELECT id, meeting_id, meeting_date, kind, text, owner, due, speaker, source, {sim} AS sim "
           f"FROM wherewe_rag_units WHERE workspace_id = %(ws)s AND meeting_id = ANY(%(ids)s) "
           f"AND embed_model = %(model)s {where} ORDER BY sim DESC LIMIT {int(limit)}")
    return [Found(*r) for r in conn.execute(sql, params).fetchall()]


def people_in(conn, workspace_id, meeting_ids) -> list[str]:
    rows = conn.execute(
        "SELECT DISTINCT x FROM (SELECT owner AS x FROM wherewe_rag_units WHERE workspace_id = %s AND meeting_id = ANY(%s) "
        "UNION SELECT speaker FROM wherewe_rag_units WHERE workspace_id = %s AND meeting_id = ANY(%s)) t WHERE x IS NOT NULL",
        (workspace_id, meeting_ids, workspace_id, meeting_ids)).fetchall()
    return [r[0] for r in rows]


def search(conn, emb, workspace_id: int, meeting_ids: list[int], question: str, k: int = 10,
           cfg: Config = Config(), rewrites=()) -> list[Found]:
    """rewrites: 같은 질문을 다른 말로 쓴 문장들 (rewrite.QueryRewriter). 조건·종류는 원래 질문에서만 읽는다."""
    if not meeting_ids:
        return []
    q = parse(question, people_in(conn, workspace_id, meeting_ids) if cfg.filters else ())
    params = {"ws": workspace_id, "ids": list(meeting_ids), "model": emb.model_id}
    if not cfg.rewrite_all and (q.want_reason or q.want_status):
        rewrites = ()
    for i, text in enumerate([question, *rewrites]):
        params[f"q{i}"] = _vec(emb.embed_query(text))
    kind_where = "" if cfg.talk else f"AND kind <> '{TALK}'"
    found = {f.id: f for f in _rows(conn, kind_where, params, POOL)}

    dates = sorted({d for (d,) in conn.execute(
        "SELECT DISTINCT meeting_date FROM wherewe_rag_units WHERE workspace_id = %s AND meeting_id = ANY(%s)",
        (workspace_id, list(meeting_ids))).fetchall()})
    seq = {d: i + 1 for i, d in enumerate(dates)}

    want = None
    if cfg.filters and q.has_filter:
        want = _matcher(q, dates)
        conds, extra = [], {}
        od = _ordinal_date(q, dates)
        if od is not None:
            conds.append("meeting_date = %(od)s")
            extra["od"] = od
        if q.month_day:
            conds.append("(due = ANY(%(dd)s)" + ("" if q.date_is_due else " OR meeting_date = ANY(%(dd)s)") + ")")
            extra["dd"] = _days(q.month_day, dates)
        if q.people:
            conds.append("(owner = ANY(%(pp)s)" + ("" if q.want_todo else " OR speaker = ANY(%(pp)s)") + ")")
            extra["pp"] = q.people
        for f in _rows(conn, f"{kind_where} AND " + " AND ".join(conds), {**params, **extra}, FILTER_POOL):
            found.setdefault(f.id, f)

    n = len(dates)
    best = max((f.sim for f in found.values()), default=0.0)
    for f in found.values():
        f.score = f.sim
        if want and want(f):
            f.score += cfg.filter_bonus
            f.why.append("조건")
        if cfg.kinds:
            if q.want_todo and f.kind == TODO:
                f.score += cfg.kind_bonus
                f.why.append("할 일")
            if q.want_reason and f.kind == TALK:
                f.score += cfg.kind_bonus
                f.why.append("이유")
            if not (q.want_reason or q.want_status) and f.kind in (DECISION, TODO):
                f.score += cfg.record_bonus
                f.why.append("기록")
        if cfg.recency and q.want_status and n > 1 and f.sim >= best - cfg.recency_band:
            r = (seq[f.meeting_date] - 1) / (n - 1)
            f.score += cfg.recency_bonus * r
            f.why.append(f"최근 {r:.2f}")
    ranked = sorted(found.values(), key=lambda f: -f.score)
    return (_merge_talk(ranked, cfg.merge_gap, cfg.merge_max) if cfg.talk and cfg.merge_gap else ranked)[:k]


def _merge_talk(ranked: list[Found], gap: int, most: int = 3) -> list[Found]:
    """붙어 있는 발언 결과를 앞선(점수가 높은) 결과 하나로 합친다. 같은 대화가 자리를 여러 개 차지하지 않게 한다.
    합친 글은 "[날짜 회의] 말한 사람: 발언 / 말한 사람: 발언" 으로 회의 순서대로 잇는다."""
    out, groups = [], []                         # group: {"m", "lo", "hi", "head", "lead", "lines": {pos: 글}}
    for f in ranked:
        pos = f.source.get("pos")
        if f.kind != TALK or pos is None:
            out.append(f)
            continue
        lead, _, body = f.text.partition("] ")
        g = next((g for g in groups if g["m"] == f.meeting_id and len(g["lines"]) < most
                  and g["lo"] - gap <= pos <= g["hi"] + gap), None)
        if g is None:
            f.source = {**f.source, "utterances": list(f.source["utterances"])}
            groups.append({"m": f.meeting_id, "lo": pos, "hi": pos, "head": f, "lead": lead + "] ", "lines": {pos: body}})
            out.append(f)
            continue
        g["lo"], g["hi"] = min(g["lo"], pos), max(g["hi"], pos)
        g["lines"][pos] = body
        h = g["head"]
        h.source["utterances"].extend(f.source["utterances"])
        h.text = g["lead"] + " / ".join(g["lines"][p] for p in sorted(g["lines"]))
        if "합침" not in h.why:
            h.why.append("합침")
    return out

def _ordinal_date(q, dates):
    if q.meeting_ordinal is None or not dates:
        return None
    return dates[q.meeting_ordinal - 1] if 0 < q.meeting_ordinal <= len(dates) else dates[-1]


def _days(month_day, dates):
    """질문의 "월 일"을 범위 회의들이 있는 해의 날짜로. 없는 날짜(2월 30일)는 버린다."""
    out = []
    for y in sorted({d.year for d in dates}):
        try:
            out.append(date(y, *month_day))
        except ValueError:
            pass
    return out


def _matcher(q, dates):
    od = _ordinal_date(q, dates)

    def ok(f: Found) -> bool:
        if od is not None and f.meeting_date != od:
            return False
        if q.month_day:
            hit = f.due is not None and (f.due.month, f.due.day) == q.month_day
            if not q.date_is_due:
                hit = hit or (f.meeting_date.month, f.meeting_date.day) == q.month_day
            if not hit:
                return False
        if q.people:
            hit = f.owner in q.people or (not q.want_todo and f.speaker in q.people)
            if not hit:
                return False
        return True
    return ok
