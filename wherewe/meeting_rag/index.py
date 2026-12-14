"""wherewe_rag_units 에 넣고 찾는다. 임베딩 모델은 팀 것(e5)을 쓴다 (wherewe/team_api.py).

검색 순서
  1. 범위(회의 목록) 안에서 벡터로 후보를 넉넉히 뽑는다
  2. 질문에 회의 순서·날짜·사람이 있으면, 그 조건에 맞는 단위를 후보에 더한다
  3. 점수 = 코사인 유사도 + 조건 맞춤 가산 + 종류 가산 + (상태 질문이면) 최근 회의 가산
  4. (v3) 할 일이 후보에 있으면, 색인할 때 이어 둔 나중 회의의 보고 발언을 그 할 일 바로 앞에 둔다
  5. (v3) 상위 결과에 회의록 기록과 발언이 둘 다 들어가게 한다
  6. (v4) 질문 종류를 LLM 으로 읽고(rewrite.QueryReader), 바뀐 결정은 바꾼 결정을 앞에 두고, 같은 할 일은 한 자리만
설정(Config)으로 각 부분을 끄고 켤 수 있다. 단계별 효과는 docs/RETRIEVAL_EXPERIMENTS.md 에 적는다.
"""
import json, re
from dataclasses import dataclass, field
from datetime import date

from .query import parse
from .units import DECISION, TALK, TODO, TOPIC, Unit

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
    # ── v3 ── 기본은 꺼 둔다 (v2 설정을 그대로 재현할 수 있게). v3 설정은 eval/retrieval_eval.py 의 own-v3
    reports: str = ""            # 할 일 뒤에 보고 발언을 붙일 질문: "" 끔, "status" 상태 질문, "status_todo" 상태·할 일 질문
    mix: int = 0                 # 상위 5개 안에 회의록 기록과 발언을 각각 최소 이만큼 (후보가 mix_band 안에 있을 때만)
    mix_band: float = 0.1        # 1등 점수에서 이만큼 안쪽 후보만 끌어올린다
    reasons: int = 0             # 이유 질문이면 상위 결정 이만큼에 이어 둔 이유 발언을 그 결정 바로 앞에 둔다 (0 이면 끔)
    topic_record: bool = False   # 미결 주제 단위도 "기록 우선" 가산을 받는다
    topics: bool = False         # (색인) 미결 주제 단위를 만든다. 검색 설정이 아니라 색인 설정이다 (eval 이 읽는다)
    # ── v4 ── 기본은 v3 까지와 같게 둔다. v4 설정은 eval/retrieval_eval.py 의 own-v4
    read: str = ""               # 질문 종류(할 일·상태·이유·예전)를 LLM 답(rewrite.QueryReader)으로 읽는다. 답이 깨지면 규칙으로
                                 # "llm" LLM 답만, "or" 규칙과 LLM 중 하나라도 그렇다면 (예전 값은 LLM 만 읽는다)
    fuse: str = "max"            # 다시 쓴 질문 유사도 합치기: "max" 원래·다시 쓴 것 중 가장 높은 것, "avg" 원래와 (다시 쓴 것 중 최고)의 평균
    dedupe: bool = False         # 같은 할 일(지난 회의 할 일 줄과 다음 회의 미완료 줄)은 가장 높은 하나만 남긴다
    supersede: bool = False      # 바뀐 결정·할 일이 후보에 있으면, 바꾼 나중 결정을 그 바로 앞에 둔다 (예전 값을 묻는 질문 빼고)
    record_todo: bool = True     # 기록 우선 가산을 할 일 단위에도 준다. False 면 결정에만 (할 일 질문이면 할 일 가산은 그대로)
    # ── v5 ──
    todo_meta: bool = True       # (색인) 할 일 임베딩 글에 담당·기한을 붙인다. 색인 설정이다 (eval 이 읽는다)
    todo_record_only: bool = False  # 할 일 질문이면 기록 우선 가산을 할 일에만 준다 (같은 낱말의 결정이 할 일을 앞서지 않게)
    embed_topic: str = "all"     # (색인) 임베딩 머리말의 회의 주제: "all" 모든 단위, "notodo" 할 일만 빼고, "talk" 발언만, "none" 안 붙임
    read_topics: bool = False    # (평가기) 질문 읽기에 회의 목록(날짜·주제)을 같이 준다 (qr3). 검색 자체는 쓰지 않는다
    read_meeting: bool = False   # (qr3) 질문 읽기가 고른 회의 번호를 회의 순서 조건으로 쓴다 (규칙이 읽은 회의·날짜가 없을 때만)
    # ── v6 ──
    aliases: bool = False        # (색인) 결정·할 일 임베딩 글에 LLM 이 읽은 다른 이름을 붙인다 (links.AliasReader, docs/SERIES_F_EVAL.md)
    reason_top: bool = False     # 이유 질문이면 이유 발언을 결정 바로 앞이 아니라 결과 맨 위에 둔다
                                 # (이유 질문에서는 결정에 가산이 없어 결정 자체가 6~9위라, 그 앞에 둬도 5위 안에 못 든다. v4 final)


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


def link_reports(conn, workspace_id: int, meetings: list[tuple[int, list[dict]]], linker, start: int | None = None) -> int:
    """회의 순서대로 [(meeting_id, 발언 목록)]. k 번째 회의의 발언과 그 앞 회의들의 할 일을 linker(LLM)로 잇는다.
    start 가 없으면 이 워크스페이스의 보고 연결을 지우고 새로 만든다 (평가기).
    start 가 있으면 meetings[start:] 회의로 들어가는 보고 연결만 지우고 그 회의들만 잇는다 (서버: 모임 하나, 새로 색인한 회의부터).
    만든 연결 수."""
    from .links import PROMPT_ID
    from .units import kdate
    if start is None:
        conn.execute("DELETE FROM wherewe_rag_links WHERE workspace_id = %s AND kind = 'report'", (workspace_id,))
    else:
        _unlink_into(conn, workspace_id, "report", [mid for mid, _ in meetings[start:]])
    todos, n = [], 0
    for k, (mid, utts) in enumerate(meetings):
        talk = _talk_ids(conn, workspace_id, mid)
        for ln in (linker(todos, utts) if start is None or k >= start else []):
            for r, u in enumerate(x for x in ln.utterances if x in talk):     # 맞장구처럼 색인 안 된 발언은 건너뛴다
                n += _link(conn, workspace_id, "report", int(ln.src), talk[u], ln.status, r, PROMPT_ID)
        for uid, text, day in conn.execute(
                "SELECT id, text, meeting_date FROM wherewe_rag_units WHERE workspace_id = %s AND meeting_id = %s AND kind = %s "
                "ORDER BY id", (workspace_id, mid, TODO)).fetchall():
            desc = re.sub(r"^\[[^\]]+\] (할 일|미완료): ", "", text).replace(" · 미완료", "")
            todos.append((str(uid), f"{desc} ({kdate(day)} 회의)"))
    return n


def link_supersede(conn, workspace_id: int, meeting_ids: list[int], linker, start: int | None = None) -> int:
    """회의 순서대로 meeting_ids. k 번째 회의의 결정과 그 앞 회의들의 결정·할 일을 linker(LLM)로 잇는다.
    from = 바뀐 지난 단위, to = 바꾼 이번 결정. start 는 link_reports 와 같다. 만든 연결 수."""
    from .links import SUPERSEDE_PROMPT_ID
    from .units import kdate
    if start is None:
        conn.execute("DELETE FROM wherewe_rag_links WHERE workspace_id = %s AND kind = 'supersede'", (workspace_id,))
    else:
        _unlink_into(conn, workspace_id, "supersede", list(meeting_ids[start:]))
    earlier, n = [], 0
    for k, mid in enumerate(meeting_ids):
        rows = conn.execute("SELECT id, kind, text, meeting_date FROM wherewe_rag_units WHERE workspace_id = %s AND meeting_id = %s "
                            "AND kind IN (%s, %s) ORDER BY id", (workspace_id, mid, DECISION, TODO)).fetchall()
        decs = [(str(uid), _bare(text)) for uid, kind, text, _ in rows if kind == DECISION]
        for ln in (linker(earlier, decs) if start is None or k >= start else []):
            for old in ln.utterances:
                n += _link(conn, workspace_id, "supersede", int(old), int(ln.src), None, 0, SUPERSEDE_PROMPT_ID)
        earlier += [(str(uid), f"{'결정' if kind == DECISION else '할 일'}: {_bare(text)} ({kdate(day)} 회의)")
                    for uid, kind, text, day in rows]
    return n


def _unlink_into(conn, workspace_id: int, kind: str, meeting_ids: list[int]):
    """meeting_ids 회의의 단위로 들어가는(to) kind 연결을 지운다"""
    if meeting_ids:
        conn.execute("DELETE FROM wherewe_rag_links WHERE workspace_id = %s AND kind = %s AND to_unit_id IN "
                     "(SELECT id FROM wherewe_rag_units WHERE workspace_id = %s AND meeting_id = ANY(%s))",
                     (workspace_id, kind, workspace_id, meeting_ids))


def _bare(text: str) -> str:
    return re.sub(r"^\[[^\]]+\] (결정|할 일|미완료): ", "", text).replace(" · 미완료", "")


def _todo_key(f) -> str:
    """같은 할 일인지 가리는 열쇠: 회의 날짜·담당·기한·남은 것 표시를 뗀 일 이름"""
    what = _bare(f.text)
    what = re.sub(r"\s*\(담당 [^()]*\)$", "", what)
    return re.sub(r"\s*:\s*[^:]*$", "", what).strip() if f.text.split("] ", 1)[-1].startswith("미완료:") else what.strip()


def link_reasons(conn, workspace_id: int, meeting_id: int, reasons) -> int:
    """links.MeetingReader 가 돌려준 이유 연결을 넣는다. Link.src 는 이 회의 결정 단위의 순번(0부터, 문자열)."""
    from .links import PROMPT_ID
    conn.execute("DELETE FROM wherewe_rag_links WHERE workspace_id = %s AND kind = 'reason' AND from_unit_id IN "
                 "(SELECT id FROM wherewe_rag_units WHERE workspace_id = %s AND meeting_id = %s)", (workspace_id, workspace_id, meeting_id))
    decs = [r[0] for r in conn.execute("SELECT id FROM wherewe_rag_units WHERE workspace_id = %s AND meeting_id = %s AND kind = %s "
                                       "ORDER BY id", (workspace_id, meeting_id, DECISION)).fetchall()]
    talk, n = _talk_ids(conn, workspace_id, meeting_id), 0
    for ln in reasons:
        i = int(ln.src)
        if i < len(decs):
            for r, u in enumerate(x for x in ln.utterances if x in talk):
                n += _link(conn, workspace_id, "reason", decs[i], talk[u], None, r, PROMPT_ID)
    return n


def _talk_ids(conn, workspace_id, meeting_id) -> dict:
    return {r[1]: r[0] for r in conn.execute(
        "SELECT id, source->'utterances'->>0 FROM wherewe_rag_units WHERE workspace_id = %s AND meeting_id = %s AND kind = %s",
        (workspace_id, meeting_id, TALK)).fetchall()}


def _link(conn, ws, kind, src, dst, status, rank, prompt_id) -> int:
    return conn.execute("INSERT INTO wherewe_rag_links (workspace_id, kind, from_unit_id, to_unit_id, status, rank, prompt_id) "
                        "VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING", (ws, kind, src, dst, status, rank, prompt_id)).rowcount


def _linked(conn, workspace_id: int, kind: str, unit_ids: list[int]) -> dict:
    """단위 id → [(상태, 이어진 발언 Found)]. 나중 회의 먼저, 한 회의 안에서는 rank 순."""
    if not unit_ids:
        return {}
    rows = conn.execute(
        "SELECT l.from_unit_id, l.status, u.id, u.meeting_id, u.meeting_date, u.kind, u.text, u.owner, u.due, u.speaker, u.source "
        "FROM wherewe_rag_links l JOIN wherewe_rag_units u ON u.id = l.to_unit_id "
        "WHERE l.workspace_id = %s AND l.kind = %s AND l.from_unit_id = ANY(%s) ORDER BY u.meeting_date DESC, l.rank",
        (workspace_id, kind, unit_ids)).fetchall()
    out = {}
    for r in rows:
        out.setdefault(r[0], []).append((r[1], Found(*r[2:], sim=0.0)))
    return out


def _vec(v) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


def _rows(conn, where: str, params: dict, limit: int, fuse: str = "max"):
    """유사도는 질문 벡터들(q0, q1, ...) 중 가장 가까운 쪽. 다시 쓴 질문이 없으면 q0 하나.
    fuse="avg" 면 원래 질문(q0)과 다시 쓴 것 중 가장 가까운 쪽의 평균 (다시 쓴 문장이 엉뚱할 때 덜 흔들리게, v4)"""
    nq = sum(1 for key in params if key.startswith("q") and key[1:].isdigit())
    s = [f"1 - (embedding <=> %(q{i})s::vector)" for i in range(nq)]
    if fuse == "avg" and nq > 1:
        sim = f"(({s[0]}) + GREATEST({', '.join(s[1:])})) / 2"
    else:
        sim = "GREATEST(" + ", ".join(s) + ")"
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
           cfg: Config = Config(), rewrites=(), flags: dict | None = None, meeting: int | None = None) -> list[Found]:
    """rewrites: 같은 질문을 다른 말로 쓴 문장들 (rewrite.QueryRewriter). 조건·종류는 원래 질문에서만 읽는다.
    flags: (v4) LLM 이 읽은 질문 종류 {"todo", "status", "reason", "past"}. cfg.read 이고 값이 있으면 규칙 대신 쓴다."""
    if not meeting_ids:
        return []
    q = parse(question, people_in(conn, workspace_id, meeting_ids) if cfg.filters else ())
    past = False
    if cfg.read and flags:
        keep = cfg.read == "or"
        q.want_todo = flags["todo"] or q.want_no_owner or q.want_no_due or (keep and q.want_todo)
        q.want_status = flags["status"] or (keep and q.want_status)
        q.want_reason = flags["reason"] or (keep and q.want_reason)
        past = flags["past"]
    if cfg.read_meeting and meeting and q.meeting_ordinal is None and q.month_day is None:
        q.meeting_ordinal = meeting
    params = {"ws": workspace_id, "ids": list(meeting_ids), "model": emb.model_id}
    if not cfg.rewrite_all and (q.want_reason or q.want_status):
        rewrites = ()
    for i, text in enumerate([question, *rewrites]):
        params[f"q{i}"] = _vec(emb.embed_query(text))
    kind_where = "" if cfg.talk else f"AND kind <> '{TALK}'"
    found = {f.id: f for f in _rows(conn, kind_where, params, POOL, cfg.fuse)}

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
        if q.want_no_owner:
            conds.append(f"kind = '{TODO}' AND owner IS NULL")
        if q.want_no_due:
            conds.append(f"kind = '{TODO}' AND due IS NULL")
        if q.people:
            conds.append("(owner = ANY(%(pp)s)" + ("" if q.want_todo else " OR speaker = ANY(%(pp)s)") + ")")
            extra["pp"] = q.people
        for f in _rows(conn, f"{kind_where} AND " + " AND ".join(conds), {**params, **extra}, FILTER_POOL, cfg.fuse):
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
            record = ((f.kind == DECISION and not (cfg.todo_record_only and q.want_todo))
                      or (f.kind == TODO and (cfg.record_todo or q.want_todo)) or (cfg.topic_record and f.kind == TOPIC))
            if not (q.want_reason or q.want_status) and record:
                f.score += cfg.record_bonus
                f.why.append("기록")
        if cfg.recency and q.want_status and n > 1 and f.sim >= best - cfg.recency_band:
            r = (seq[f.meeting_date] - 1) / (n - 1)
            f.score += cfg.recency_bonus * r
            f.why.append(f"최근 {r:.2f}")
    if cfg.reports and (q.want_status or (cfg.reports == "status_todo" and q.want_todo)):
        todos = sorted((f for f in found.values() if f.kind == TODO), key=lambda f: -f.score)[:k]
        for tid, reps in _linked(conn, workspace_id, "report", [f.id for f in todos]).items():
            status, rep = reps[0]                       # 가장 나중 회의의 가장 직접적인 보고 하나
            _put_before(found, found[tid], rep, 0, f"보고:{status}")
    if cfg.reasons and q.want_reason:
        decs = sorted((f for f in found.values() if f.kind == DECISION), key=lambda f: -f.score)[:cfg.reasons]
        top = max((f.score for f in found.values()), default=0.0)
        rank = {f.id: i for i, f in enumerate(decs)}
        for did, reps in _linked(conn, workspace_id, "reason", [f.id for f in decs]).items():
            for i, (_, rep) in enumerate(reps[:3]):
                if cfg.reason_top:                     # 점수가 높은 결정의 이유일수록, 한 결정 안에서는 앞 이유일수록 위
                    rep = found.setdefault(rep.id, rep)
                    rep.score = max(rep.score, top + 1e-3 * (len(decs) - rank[did]) - 1e-4 * i)
                    rep.why.append("이유↑")
                else:
                    _put_before(found, found[did], rep, i, "이유")
    if cfg.supersede and not past:
        olds = sorted((f for f in found.values() if f.kind in (DECISION, TODO)), key=lambda f: -f.score)[:k]
        newer = _linked(conn, workspace_id, "supersede", [f.id for f in olds])
        for f in olds:
            chain, seen = newer.get(f.id), {f.id}
            while chain:                                 # 여러 번 바뀌었으면 가장 나중 결정까지 따라간다
                last = chain[0][1]
                if last.id in seen:
                    break
                seen.add(last.id)
                nxt = _linked(conn, workspace_id, "supersede", [last.id]).get(last.id)
                if not nxt:
                    _put_before(found, found[f.id], last, 0, "바뀜")
                chain = nxt
    ranked = sorted(found.values(), key=lambda f: -f.score)
    if cfg.dedupe:
        ranked = _dedupe(ranked)
    if cfg.mix:
        ranked = _mix(ranked, cfg.mix, cfg.mix_band)
    return (_merge_talk(ranked, cfg.merge_gap, cfg.merge_max) if cfg.talk and cfg.merge_gap else ranked)[:k]


def _dedupe(ranked: list[Found]) -> list[Found]:
    """같은 할 일이 여러 자리를 차지하지 않게, 할 일 단위는 일 이름마다 가장 높은 하나만 앞에 두고 나머지는 뒤로 보낸다"""
    head, tail, seen = [], [], set()
    for f in ranked:
        key = _todo_key(f) if f.kind == TODO else None
        if key and key in seen:
            tail.append(f)
            continue
        if key:
            seen.add(key)
        head.append(f)
    return head + tail


def _put_before(found: dict, anchor: Found, f: Found, i: int, why: str):
    """f 를 anchor 바로 앞(i 번째)에 둔다. 이미 더 높으면 그대로."""
    f = found.setdefault(f.id, f)
    want = anchor.score + 1e-3 - i * 1e-4
    if f.score < want:
        f.score = want
        f.why.append(why)


def _mix(ranked: list[Found], least: int, band: float, top: int = 5) -> list[Found]:
    """상위 top 개 안에 기록(결정·할 일)과 발언이 각각 least 개 이상 있게 한다. 모자란 쪽은 1등 점수에서 band 안쪽
    후보만 끌어올리고, 그 자리는 넘치는 쪽의 가장 낮은 결과가 내준다. 가산이 한쪽 종류로 상위를 다 채우는 것을 막는다
    ("앱 이름은 정했어?"처럼 논의만 된 것을 물으면 비슷한 결정 줄이 상위를 다 차지해 발언이 밀렸다, v2 final)."""
    if not ranked:
        return ranked
    best = ranked[0].score
    head, tail = ranked[:top], ranked[top:]
    for want_talk in (True, False):
        is_want = (lambda f: f.kind == TALK) if want_talk else (lambda f: f.kind != TALK)
        need = least - sum(1 for f in head if is_want(f))
        pulls = [f for f in tail if is_want(f) and f.score >= best - band][:max(need, 0)]
        for f in pulls:
            give = max((i for i, h in enumerate(head) if not is_want(h)), default=None)
            if give is None or sum(1 for h in head if not is_want(h)) <= least:
                break
            tail.insert(0, head.pop(give))
            tail.remove(f)
            head.append(f)
            f.why.append("섞기")
    head.sort(key=lambda f: -f.score)
    tail.sort(key=lambda f: -f.score)
    return head + tail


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
        if (q.want_no_owner or q.want_no_due) and f.kind != TODO:
            return False
        if q.want_no_owner and f.owner is not None:
            return False
        if q.want_no_due and f.due is not None:
            return False
        if q.people:
            hit = f.owner in q.people or (not q.want_todo and f.speaker in q.people)
            if not hit:
                return False
        return True
    return ok
