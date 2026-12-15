"""답변 평가: 팀 RAG 대 회의 RAG (기준: wherewe/docs/ANSWER_EVAL_RAG.md, 고정).
서버 코드 그대로(RealAI.ask) 돈다. 방식(team / meeting)과 답변 표본(0·1·2)마다 한 번만 돌린다. 끝나면 잠긴다.

  # 준비: 시험 DB (검색 평가와 같다)
  set -a && . ./.env && set +a && export RAG_DATABASE_URL="$RAG_TEST_DATABASE_URL" HF_HUB_OFFLINE=1
  python -m wherewe.eval.answer_rag_eval --method team --sample 0 --provider echo   # 모양 점검·토큰 어림 (모델 안 부름, 결과 따로)
  python -m wherewe.eval.answer_rag_eval --method meeting --sample 0                # 진짜 (정답 요약이 확정된 뒤에만)
  python -m wherewe.eval.answer_rag_eval --report                                   # 다 돈 뒤 비교표

- 질문은 각 시리즈(C·D·E)가 끝난 뒤의 새 회의에서 묻는다. 서버 DB 에 시리즈마다 회의 4개(발언·회의록 연결)와 질문용 회의 1개를 만든다
- 회의 RAG 의 색인 LLM·질문 읽기는 검색 평가 캐시만 쓴다. 캐시에 없으면 모델을 부르지 않고 멈춘다 (새 비용 0 을 보장)
- 답변·판정 LLM 답은 캐시 파일에 원문으로 남긴다 (wherewe/eval/cache/answer_rag.json, answer_judge_rag.json)
- WhereWe 표는 시험 DB 의 answer_eval 스키마에 따로 둔다. 같은 시험 DB 로 도는 시험(test_*.py)이 public 표를 비워도 평가가 끊기지 않게.
  팀 회의록 조각(rag_documents·rag_chunks)과 vector 확장은 public 것을 읽는다 (search_path = answer_eval, public)
"""
import argparse, hashlib, json, os, pathlib, sys, time
from datetime import date, datetime, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
SYN = ROOT / "wherewe/data/synthetic"
GOLD = SYN / "answers_rag_gold.json"
CACHE = ROOT / "wherewe/eval/cache"
ANSWER_CACHE, JUDGE_CACHE = CACHE / "answer_rag.json", CACHE / "answer_judge_rag.json"
OUT = ROOT / "out/answer_rag"
SERIES = ("C", "D", "E")
SCHEMA = "answer_eval"
WS = 1                        # 팀 RAG 회의록 문서가 들어 있는 작업공간 (검색 평가의 TeamRetriever 와 같다)
PRICE_IN, PRICE_OUT = 0.10, 0.50
TOPK = 5


def tokens(text):
    try:
        import tiktoken
        return len(tiktoken.get_encoding("o200k_base").encode(text))
    except ImportError:
        return len(text) // 2


class CachedLLM:
    """(모델, 표본, 지시문, 입력) 열쇠로 답 원문과 토큰을 파일에 남긴다. 같은 열쇠면 다시 부르지 않는다."""

    def __init__(self, llm, path, sample, name):
        self.llm, self.path, self.sample, self.name = llm, path, sample, name
        self.cache = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else {}      # path 가 없으면 남기지 않는다 (점검)
        self.new_calls = self.new_in = self.new_out = 0
        self.all_in = self.all_out = self.all_calls = 0

    def generate(self, system, user, timeout_s):
        h = hashlib.sha1((system + "\x00" + user).encode("utf-8")).hexdigest()
        k = f"{self.name}|s{self.sample}|{h}"
        if k not in self.cache:
            r = self.llm.generate(system, user, timeout_s)
            self.cache[k] = {"text": r.text, "in": r.input_tokens or 0, "out": r.output_tokens or 0}
            self.new_calls += 1
            self.new_in += self.cache[k]["in"]
            self.new_out += self.cache[k]["out"]
            if self.path:
                self.path.write_text(json.dumps(self.cache, ensure_ascii=False, indent=1), encoding="utf-8")
        c = self.cache[k]
        self.all_calls += 1
        self.all_in += c["in"]
        self.all_out += c["out"]
        from wherewe.team_api import Reply
        return Reply(c["text"], input_tokens=c["in"], output_tokens=c["out"])


class EchoLLM:
    """모델을 부르지 않는 점검용. 토큰은 o200k 로 센다. 답변은 '없음', 판정은 false."""
    model = name = "echo"

    def __init__(self):
        self.calls, self.inp = 0, []

    def generate(self, system, user, timeout_s):
        from wherewe.team_api import Reply
        self.calls += 1
        n = tokens(system) + tokens(user)
        self.inp.append(n)
        text = '{"same": false}' if "same" in system else '{"meeting": {"text": "", "cites": []}, "past": {"text": "", "cites": []}, "general": {"text": ""}}'
        return Reply(text, input_tokens=n, output_tokens=0)


class NoCallLLM:
    """회의 RAG 의 색인·질문 읽기용. 캐시 열쇠가 같도록 모델 이름만 진짜와 같게 두고, 불리면 멈춘다."""

    def __init__(self, model):
        self.model = self.name = model

    def generate(self, system, user, timeout_s):
        raise RuntimeError("캐시에 없는 회의 RAG LLM 호출 (평가는 새 호출 없이 돌아야 함)")


class Spy:
    """검색 결과를 붙잡아 둔다 (RealAI 는 답만 돌려주므로)"""

    def __init__(self, inner):
        self.inner, self.last, self.error = inner, None, None

    def __call__(self, ws, docs, query, k):
        self.last, self.error = None, None
        try:
            self.last = self.inner(ws, docs, query, k)
        except Exception as e:                  # RealAI 는 검색 오류를 삼키고 회의 칸만으로 답하므로 여기서 붙잡아 둔다
            self.error = e
            raise
        return self.last


class Interference(Exception):
    """같은 시험 DB 를 다른 시험이 비워 평가용 회의가 사라짐"""


# ── 서버 DB 준비: 시리즈마다 회의 4개 + 질문용 회의 ──

def setup_meetings(conn):
    """시리즈 → (질문용 회의 번호, {회의 번호: 회의 이름(C1..)})"""
    from wherewe.api import store
    out = {}
    for s in SERIES:
        tag = f"eval-answer-{s}"
        old = [r[0] for r in conn.execute("SELECT id FROM wherewe_meetings WHERE series = %s", (tag,)).fetchall()]
        if old:
            conn.execute("DELETE FROM wherewe_rag_units WHERE workspace_id = %s AND meeting_id = ANY(%s)", (WS, old))
            conn.execute("DELETE FROM wherewe_meetings WHERE id = ANY(%s)", (old,))
        names, last = {}, None
        for i in range(1, 5):
            m = f"{s}{i}"
            mins = json.load(open(SYN / "minutes" / f"{m}.minutes.json", encoding="utf-8"))
            doc = conn.execute("SELECT status FROM rag_documents WHERE source_type = 'minutes' AND doc_id = %s AND workspace_id = %s",
                               (mins["meetingId"], WS)).fetchone()
            if not doc or doc[0] != "ready":
                sys.exit(f"팀 RAG 에 {m} 회의록(doc {mins['meetingId']})이 없음. 먼저 검색 평가 team 을 한 번 돌린다")
            day = datetime.fromisoformat(mins["meetingStartAt"]).date()
            rows = [json.loads(line) for line in open(SYN / f"{m}.script.jsonl", encoding="utf-8")]
            mt = store.create_meeting(conn, f"{m} 회의", tag, day, WS)
            store.add_utterances(conn, mt["id"], [{"seq": j, "text": r["text"], "speaker": r["speaker"]} for j, r in enumerate(rows, 1)])
            store.set_minutes_doc(conn, mt["id"], mins["meetingId"])
            names[mt["id"]] = m
            last = day
        ask = store.create_meeting(conn, f"{s}5 질문용 회의", tag, last + timedelta(days=7), WS)
        out[s] = (ask["id"], names)
    return out


# ── 정답 판정 ──

def ref_maps():
    """(회의록 doc, 줄 글) → 항목 번호 (팀 조각), 회의 이름 → (줄 칸 이름 → 항목 번호 목록, 발언 순번 → 발언 번호)"""
    from rag.loaders.minutes import section_lines
    line_items, maps = {}, {}
    for s in SERIES:
        for i in range(1, 5):
            m = f"{s}{i}"
            mins = json.load(open(SYN / "minutes" / f"{m}.minutes.json", encoding="utf-8"))
            mp = json.load(open(SYN / "minutes" / f"{m}.minutes.map.json", encoding="utf-8"))["lines"]
            for sec in mins["sections"]:
                ids = mp.get(sec["title"], [])
                for j, text in enumerate(section_lines(sec["content"])):
                    line_items[(mins["meetingId"], text)] = set(ids[j:j + 1])
            utt = {str(j): json.loads(line)["id"] for j, line in enumerate(open(SYN / f"{m}.script.jsonl", encoding="utf-8"), 1)}
            maps[m] = (mp, utt)
    return line_items, maps


def hit_refs(h, line_items, maps, names):
    if "source" not in h:                                   # 팀 조각
        return line_items.get((h["doc"], h["text"]), set())
    mp, utt = maps[names[h["meetingId"]]]
    refs = {utt[u] for u in h["source"].get("utterances", []) if u in utt}
    for title, i in h["source"].get("lines", []):
        refs.update(mp.get(title, [])[i:i + 1])
    return refs


def covered(refs_list, golds, keys, need_all=False):
    """need_all: 정답 항목이 모두 있어야 한다 (M 묶기 — 답에 항목이 다 나와야 맞으므로)"""
    from wherewe.eval.retrieval_eval import Hit, covers
    found = [g for g in golds if any(covers(Hit(r, ""), g, keys) for r in refs_list)]
    return len(found) == len(golds) if need_all else bool(found)


# ── 실행 ──

def run(method, sample, provider, force, recheck=False, judge_new=False):
    from wherewe.api import store
    from wherewe.api.real_ai import RagSearch, RealAI
    from wherewe.db.db import connect, database_url
    from wherewe.db.migrate import migrate
    from wherewe.eval.retrieval_eval import key_utterances
    from wherewe.eval.run_eval import JUDGE, JUDGE_VERSION
    from wherewe.meeting_rag.serve import MeetingRagSearch
    from wherewe.team_api import embedder

    gold = json.load(open(GOLD, encoding="utf-8"))
    if provider != "echo" and gold["status"] != "confirmed":
        sys.exit("정답 요약이 아직 확정되지 않았다 (answers_rag_gold.json status). 점검은 --provider echo")
    pv = os.environ.get("WHEREWE_ASK_PROMPT")                # --prompt v4 등: 지시문 판 비교 (docs/ANSWER_CAUSE.md). 결과는 <방식>-<판>/ 에
    tag = f"{method}{'-' + pv if pv else ''}/s{sample}" + ("-echo" if provider == "echo" else "")
    if recheck:                                  # 점검: 받아 둔 답을 지금 코드의 근거 검사로 다시 본다. 새 호출 없음, 본 결과는 그대로
        tag = f"recheck/{method}/s{sample}"
    out = OUT / f"{tag}.json"
    if out.exists() and provider != "echo" and not force and not recheck:
        sys.exit(f"{out} 가 있다. 방식·표본마다 한 번만 돈다 (--force 는 기준상 쓰지 않는다)")
    if provider == "echo":
        raw, tmo, model = EchoLLM(), 40.0, "echo"
    else:
        from wherewe.team_api import make_llm
        raw, tmo = make_llm(RAG_LLM_PROVIDER="openai")
        model = raw.model
        judge_raw = raw
        if recheck:
            raw = NoCallLLM(model)                   # 답변은 받아 둔 것만
            judge_raw = raw if not judge_new else judge_raw     # --judge-new: 판정 캐시에 없는 답만 새로 판정 (승인 뒤)
    echo = provider == "echo"
    answer_llm = CachedLLM(raw, None if echo else ANSWER_CACHE, sample, f"{model}|answer-3box-v1")
    judge_llm = CachedLLM(raw if echo else judge_raw, None if echo else JUDGE_CACHE, sample, f"{model}|{JUDGE_VERSION}")

    index_model = os.environ.get("RAG_LLM_MODEL")          # 검색 평가 캐시 열쇠의 모델 이름 (gpt-6-luna)
    if not index_model:
        sys.exit("RAG_LLM_MODEL 이 없음 (.env)")
    os.environ["PGOPTIONS"] = f"-c search_path={SCHEMA},public"       # 이 프로세스의 모든 DB 연결 (팀 검색 연결 포함)
    url = database_url()
    conn = connect(url)
    conn.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
    migrate(conn)
    asks = setup_meetings(conn)
    emb = embedder(threads=2)
    team = RagSearch(url)
    team.embedder = emb
    if method == "team":
        search = Spy(team)
    else:
        qcache = CACHE / ("query_read.json" if sample == 0 else f"query_read.s{sample}.json")
        search = Spy(MeetingRagSearch(url=url, emb=emb, llm=NoCallLLM(index_model), timeout_s=5, fallback=None, caches={
            "reader": CACHE / "meeting_read.json", "reports": CACHE / "report_links.json",
            "supersede": CACHE / "supersede_links.json", "aliases": CACHE / "alias_read.json", "query": qcache}))   # v6: 다른 이름도 검색 평가 캐시
    ai = RealAI(llm=answer_llm, timeout_s=tmo, search=team, ask_search=search)
    line_items, maps = ref_maps()
    keys = key_utterances()
    names_all = {mid: m for s in SERIES for mid, m in asks[s][1].items()}
    rows, t0, interrupted = [], time.time(), []
    from psycopg.errors import ForeignKeyViolation
    for q in gold["questions"]:
        for attempt in range(4):                 # 다른 시험이 DB 를 비우면 회의를 다시 만들고 그 문항만 다시 묻는다 (답은 캐시라 같은 입력이면 돈이 안 든다)
            try:
                res = ai.ask(conn, q["question"], asks[q["series"]][0])
                ans = store.get_answer(conn, res["answerId"])
                if isinstance(search.error, ForeignKeyViolation) or ans is None:
                    raise Interference()
                if search.error is not None:
                    sys.exit(f"{q['id']}: 검색 오류 {type(search.error).__name__}: {search.error}")
                break
            except (ForeignKeyViolation, Interference):
                print(f"  {q['id']}: 평가용 회의가 사라짐 → 다시 만들고 다시 묻기 ({attempt + 1})", flush=True)
                interrupted.append(q["id"])
                asks = setup_meetings(conn)
                names_all = {mid: m for s in SERIES for mid, m in asks[s][1].items()}
        else:
            sys.exit(f"{q['id']}: 다른 시험의 간섭이 계속됨")
        hits = list(search.last or [])
        info = dict(getattr(search.last, "info", None) or {})
        if info.get("readError") or info.get("via") == "team" and method == "meeting":
            sys.exit(f"{q['id']}: 회의 RAG 가 캐시만으로 돌지 못함 {info}")
        refs = [hit_refs(h, line_items, maps, names_all) for h in hits]
        golds = [q["latest"]] if q["latest"] else q["gold"]
        past = ans["past"] or {}
        cited = [refs[c - 1] for c in past.get("cites", []) if 1 <= c <= len(refs)]
        row = {"id": q["id"], "series": q["series"], "category": q["category"], "status": ans["status"],
               "past": past.get("text"), "meeting": (ans["meeting"] or {}).get("text"), "notes": ans["notes"],
               "top5": [h["text"] for h in hits[:TOPK]], "refs5": [sorted(r) for r in refs[:TOPK]]}
        if q["expect"] == "not_found":
            row["correct"] = ans["status"] == "not_found"
        else:
            row["recall5"] = covered(refs[:TOPK], golds, keys, need_all=q["category"] == "M")
            row["evidence"] = covered(cited, golds, keys) if ans["status"] == "answered" else None
            same = None
            if ans["status"] == "answered":
                txt = " ".join(x for x in (row["meeting"], row["past"]) if x)
                try:
                    j = judge_llm.generate(JUDGE, f"질문: {q['question']}\n정답 요약: {q['gold_answer']}\n모델의 답: {txt}", 40.0).text
                except RuntimeError:                 # 점검(--recheck)에서 판정 캐시에 없는 답: 판정하지 않고 표시만 한다
                    j, row["judge_pending"] = "", True
                try:
                    same = bool(json.loads(j[j.index("{"):j.rindex("}") + 1]).get("same"))
                except ValueError:
                    same = None
            row["same"] = same
            row["correct"] = same is True
            row["cause"] = None if row["correct"] else ("검색" if not row["recall5"] else "답변")
        rows.append(row)
        print(f"  {q['id']} {ans['status']:9} {'O' if row['correct'] else 'X'}", flush=True)
    cost = (answer_llm.new_in + judge_llm.new_in) * PRICE_IN / 1e6 + (answer_llm.new_out + judge_llm.new_out) * PRICE_OUT / 1e6
    summary = summarize(rows)
    doc = {"method": method, "sample": sample, "provider": provider, "model": model, "gold_version": gold["version"],
           "gold_status": gold["status"], "judge": JUDGE_VERSION, "ran_at": datetime.now().isoformat(timespec="seconds"),
           "seconds": round(time.time() - t0),
           "llm": {"answer": {"calls": answer_llm.all_calls, "new": answer_llm.new_calls, "in": answer_llm.all_in, "out": answer_llm.all_out},
                   "judge": {"calls": judge_llm.all_calls, "new": judge_llm.new_calls, "in": judge_llm.all_in, "out": judge_llm.all_out},
                   "new_cost_usd": round(cost, 4)},
           "summary": summary, "rows": rows, "interference_retries": interrupted}
    if provider == "echo":
        doc["echo_input_tokens"] = raw.inp
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary["all"], ensure_ascii=False))
    print(f"새 호출: 답변 {answer_llm.new_calls}번, 판정 {judge_llm.new_calls}번, 약 ${cost:.4f} → {out}")
    conn.close()


def summarize(rows):
    def part(rs):
        ans = [r for r in rs if r["category"] != "N"]
        none = [r for r in rs if r["category"] == "N"]
        by = {}
        for c in "POMVW":
            cr = [r for r in ans if r["category"] == c]
            by[c] = {"n": len(cr), "correct": sum(r["correct"] for r in cr), "recall5": sum(r["recall5"] for r in cr)}
        return {"answer_n": len(ans), "correct": sum(r["correct"] for r in ans),
                "answered": sum(r["status"] == "answered" for r in ans),
                "evidence": sum(bool(r["evidence"]) for r in ans), "recall5": sum(r["recall5"] for r in ans),
                "none_n": len(none), "none_correct": sum(r["correct"] for r in none),
                "cause_search": sum(r.get("cause") == "검색" for r in ans), "cause_answer": sum(r.get("cause") == "답변" for r in ans),
                "by_category": by}
    return {"all": part(rows), **{s: part([r for r in rows if r["series"] == s]) for s in SERIES}}


def report():
    """다 돈 결과를 모아 비교표 (out/answer_rag/report.md)"""
    runs = {}
    for f in sorted(OUT.glob("*/s[0-9].json")):
        d = json.load(open(f, encoding="utf-8"))
        runs.setdefault(d["method"], {})[d["sample"]] = d
    L = [f"# 답변 평가: 팀 RAG 대 회의 RAG (기준 docs/ANSWER_EVAL_RAG.md)", ""]

    def rng(method, get):
        got = runs.get(method, {})
        if 0 not in got:                                  # 본 결과는 표본 0 이다. 없으면 비워 둔다 (다른 표본을 대신 쓰지 않는다)
            return "-"
        vals = [get(got[s]["summary"]) for s in sorted(got)]
        return f"{get(got[0]['summary'])}" + (f" ({min(vals)}~{max(vals)}, 표본 {len(vals)}개)" if len(vals) > 1 else "")
    for scope in ("all", "E"):
        L += [f"## {'전체 126문항' if scope == 'all' else '시리즈 E 만 (처음 본 데이터)'} — 표본 0 (세 표본 최소~최대)", "",
              "| 지표 | team | meeting |", "|---|---|---|"]
        L.append(f"| 답 정확도 | {rng('team', lambda s: s[scope]['correct'])} | {rng('meeting', lambda s: s[scope]['correct'])} |")
        for c in "POMVW":
            L.append(f"| └ {c} | {rng('team', lambda s, c=c: s[scope]['by_category'][c]['correct'])} | "
                     f"{rng('meeting', lambda s, c=c: s[scope]['by_category'][c]['correct'])} |")
        L.append(f"| 없음 정확도 | {rng('team', lambda s: s[scope]['none_correct'])} | {rng('meeting', lambda s: s[scope]['none_correct'])} |")
        L.append(f"| 근거 일치 | {rng('team', lambda s: s[scope]['evidence'])} | {rng('meeting', lambda s: s[scope]['evidence'])} |")
        L.append(f"| 검색 recall@5 | {rng('team', lambda s: s[scope]['recall5'])} | {rng('meeting', lambda s: s[scope]['recall5'])} |")
        L.append(f"| 틀린 원인: 검색 / 답변 | {rng('team', lambda s: s[scope]['cause_search'])} / {rng('team', lambda s: s[scope]['cause_answer'])} | "
                 f"{rng('meeting', lambda s: s[scope]['cause_search'])} / {rng('meeting', lambda s: s[scope]['cause_answer'])} |")
        L.append("")
    total = sum(d["llm"]["new_cost_usd"] for m in runs.values() for d in m.values())
    L.append(f"새 호출 비용 합계 약 ${total:.4f}")
    (OUT / "report.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--method", choices=["team", "meeting"])
    ap.add_argument("--sample", type=int, choices=[0, 1, 2], default=0)
    ap.add_argument("--provider", default="openai", choices=["openai", "echo"])
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--recheck", action="store_true", help="받아 둔 답을 지금 근거 검사로 다시 보기 (새 호출 0, out/answer_rag/recheck/)")
    ap.add_argument("--judge-new", action="store_true", help="--recheck 에서 판정 캐시에 없는 답만 새로 판정 (요금 발생)")
    ap.add_argument("--prompt", help="세 칸 답변 지시문 판 (예: v4). 없으면 서버 기본")
    ap.add_argument("--set", default="cde", choices=["cde", "f"], help="f: 시리즈 F (docs/SERIES_F_EVAL.md, 정답 answers_rag_gold_f.json, 결과 out/answer_rag_f)")
    a = ap.parse_args()
    if a.set == "f":
        global SERIES, GOLD, OUT
        SERIES, GOLD, OUT = ("F",), SYN / "answers_rag_gold_f.json", ROOT / "out/answer_rag_f"
    if a.prompt:
        os.environ["WHEREWE_ASK_PROMPT"] = a.prompt
    if a.report:
        return report()
    if not a.method:
        ap.error("--method 가 필요함")
    run(a.method, a.sample, a.provider, a.force, a.recheck, a.judge_new)


if __name__ == "__main__":
    main()
