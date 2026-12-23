"""회의 준비 조사 평가 (기준: wherewe/docs/PREP_AGENT.md). 방식 links / fixed / agent / all 을 같은 항목·같은 검사로 견준다.

  # 준비: 시험 DB 와 C~F 회의록 (검색 평가와 같다)
  set -a && . ./.env && set +a && export RAG_DATABASE_URL="$RAG_TEST_DATABASE_URL" HF_HUB_OFFLINE=1 PYTHONPATH=.
  python -m wherewe.eval.prep_eval --mode links                          # 0원
  python -m wherewe.eval.prep_eval --mode agent --provider echo          # 리허설: 모델 안 부름, 입력 토큰만 셈 (0원)
  python -m wherewe.eval.prep_eval --mode agent --sample 0 --provider openai    # 진짜 (승인 뒤에만)
  python -m wherewe.eval.prep_eval --report

- 정답: data/synthetic/prep_gold_<set>.json. set 이 final 이면 status 가 confirmed 일 때만 돈다
- 색인 LLM(보고 잇기 등)은 검색 평가 캐시만 쓴다. 모델 답과 질문 읽기 답은 eval/cache/prep/ 에 원문으로 남긴다
- WhereWe 표는 시험 DB 의 prep_eval_<방식> 스키마에 따로 둔다 (answer_rag_eval 과 같은 까닭)
"""
import argparse, json, os, pathlib, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from wherewe.eval import answer_rag_eval as A

SYN, CACHE = A.SYN, A.CACHE
MINE = CACHE / "prep"
OUT = A.ROOT / "wherewe/eval/results/prep"
MODES = ("links", "fixed", "agent", "all")
CLOSED = ("끝남", "바뀜")
MAX_USD = 0.10          # 한 번 실행(방식 하나·표본 하나)의 새 호출이 이 비용을 넘으면 멈춘다. 받은 답은 캐시에 남아 다시 돌리면 이어진다


class LockedCache(A.CachedLLM):
    """항목을 여러 개 같이 조사하므로 캐시 읽기·쓰기만 잠근다 (모델 호출은 같이 돈다)"""

    def __init__(self, *a):
        super().__init__(*a)
        self.lock, self.wait = threading.Lock(), 0.0

    def generate(self, system, user, timeout_s):
        import hashlib
        from wherewe.team_api import Reply
        k = f"{self.name}|s{self.sample}|" + hashlib.sha1((system + "\x00" + user).encode("utf-8")).hexdigest()
        with self.lock:
            c = self.cache.get(k)
        if c is None:
            if (self.new_in * A.PRICE_IN + self.new_out * A.PRICE_OUT) / 1e6 > MAX_USD:
                raise RuntimeError(f"비용 상한 ${MAX_USD} 에 도달")
            t = time.time()
            r = self.llm.generate(system, user, timeout_s)
            c = {"text": r.text, "in": r.input_tokens or 0, "out": r.output_tokens or 0}
            with self.lock:
                self.wait += time.time() - t
                self.cache[k] = c
                self.new_calls += 1
                self.new_in += c["in"]
                self.new_out += c["out"]
                if self.path:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    self.path.write_text(json.dumps(self.cache, ensure_ascii=False, indent=1), encoding="utf-8")
        with self.lock:
            self.all_calls += 1
            self.all_in += c["in"]
            self.all_out += c["out"]
        return Reply(c["text"], input_tokens=c["in"], output_tokens=c["out"])


class Rehearsal:
    """모델을 부르지 않는다. 에이전트가 가장 흔히 밟을 길(찾기 → 단서 둘레 읽기 → 결론)을 흉내 내고 토큰을 센다. 답의 내용은 뜻이 없다."""
    model = name = "echo"

    def generate(self, system, user, timeout_s):
        import re
        from wherewe.team_api import Reply
        n = A.tokens(system) + A.tokens(user)
        what = re.search(r"(?:할 일|미룬 주제): (.+?)(?: —| \(담당|$)", user, re.M)
        hint = re.search(r"- (\d+)번 회의 (\d+)줄", user)
        ev = [[int(hint[1]), int(hint[2])]] if hint else []
        a = {"status": "안 끝남" if ev else "말 없음", "evidence": ev, "reason": "", "agenda": ""}
        if "[항목]" in user:
            out = {"items": [{"id": i, **a, "evidence": []} for i in re.findall(r"^(i\d+)\.", user, re.M)]}
        elif "[도구]" not in system:
            out = a
        elif "[도구 search_meetings" not in user:
            out = {"tool": "search_meetings", "args": {"query": what[1][:40] if what else "할 일"}}
        elif hint and "[도구 read_lines" not in user:
            out = {"tool": "read_lines", "args": {"meeting": ev[0][0], "from": max(1, ev[0][1] - 3), "to": ev[0][1] + 5}}
        elif not hint and user.count("[도구 search_meetings") < 2:
            out = {"tool": "search_meetings", "args": {"query": (what[1][:40] if what else "") + " 진행"}}
        else:
            out = {"tool": "conclude", "args": a}
        text = json.dumps(out, ensure_ascii=False)
        return Reply(text, input_tokens=n, output_tokens=A.tokens(text))


def gold_of(which):
    return json.load(open(SYN / f"prep_gold_{which}.json", encoding="utf-8"))


def match(items, gold, names):
    """정답 → 조사 항목. 할 일은 회의록 줄 번호 표(map.json)로, 미룬 주제는 처음 나온 회의의 발언 줄 겹침으로 맞춘다."""
    maps = {m: json.load(open(SYN / "minutes" / f"{m}.minutes.map.json", encoding="utf-8"))["lines"] for m in names}
    out = {}
    for g in gold:
        for it in items:
            if it.kind != g["kind"]:
                continue
            for n, src in it.refs:
                m = names[n - 1]
                hit = (g["id"] in [x for title, i in src.get("lines", []) for x in maps[m].get(title, [])[i:i + 1]] if g["kind"] == "todo"
                       else m == g["meeting"] and set(map(int, src.get("utterances", []))) & set(g["lines"]))
                if hit:
                    out.setdefault(g["id"], it.key)
    return out


def score(rows):
    def part(rs):
        ok = lambda r: r["got"] in (r["gold"], *r["also"])
        closed = lambda s: s in CLOSED
        return {"n": len(rs), "status": sum(ok(r) for r in rs),
                "open_closed": sum(ok(r) or (r["got"] not in (None, "확인 필요") and closed(r["got"]) == closed(r["gold"])) for r in rs),
                "wrong_close": sum(closed(r["got"]) and not closed(r["gold"]) and not ok(r) for r in rs),
                "check": sum(r["got"] == "확인 필요" for r in rs), "missing": sum(r["got"] is None for r in rs)}
    return {"all": part(rows), "todo": part([r for r in rows if r["kind"] == "todo"]), "topic": part([r for r in rows if r["kind"] == "topic"])}


def run(mode, sample, provider, which):
    from wherewe.agents.prep_agent import PROMPT_VERSION, Prep
    from wherewe.api import store
    from wherewe.db.db import connect, database_url
    from wherewe.db.migrate import migrate
    from wherewe.meeting_rag.history import History
    from wherewe.meeting_rag.serve import MeetingRagSearch
    from wherewe.team_api import embedder, make_llm

    gold = gold_of(which)
    if which == "final" and provider == "openai" and gold["status"] != "confirmed":
        sys.exit("최종 정답이 아직 확정되지 않았다 (status). 리허설은 --provider echo")
    echo = provider == "echo" or mode == "links"
    out = OUT / which / (f"{mode}-echo.json" if provider == "echo" else f"{PROMPT_VERSION}-{mode}-s{sample}.json" if mode != "links" else "links.json")
    if which == "final" and provider == "openai" and out.exists():
        sys.exit(f"{out} 가 있다. 최종은 방식·표본마다 한 번만 돈다")
    A.SERIES, A.SCHEMA = tuple(gold["series"]), f"prep_eval_{mode}"        # 방식마다 따로: 여러 방식을 같이 돌려도 서로의 회의를 지우지 않게
    os.environ["PGOPTIONS"] = f"-c search_path={A.SCHEMA},public"
    url, model = database_url(), os.environ["RAG_LLM_MODEL"]
    conn = connect(url)
    conn.execute(f"CREATE SCHEMA IF NOT EXISTS {A.SCHEMA}")
    migrate(conn)
    asks = A.setup_meetings(conn)
    raw, tmo = (Rehearsal(), 40.0) if echo else make_llm(RAG_LLM_PROVIDER="openai")
    llm = LockedCache(raw, None if echo else MINE / f"{mode}.json", sample, f"{raw.model}|{PROMPT_VERSION}")
    index = MeetingRagSearch(url=url, emb=embedder(threads=2), llm=A.NoCallLLM(model) if echo else raw, timeout_s=tmo, caches={
        "reader": CACHE / "meeting_read.json", "reports": CACHE / "report_links.json", "supersede": CACHE / "supersede_links.json",
        "aliases": CACHE / "alias_read.json", "query": MINE / f"query.{mode}.s{sample}.json"})
    MINE.mkdir(parents=True, exist_ok=True)
    rows, extra, t0, errors = [], [], time.time(), 0
    usage = {"calls": 0, "in": 0, "out": 0}

    def series(s):
        hist = History(index, A.WS, store_docs[s])
        items = hist.items()
        t = time.time()
        res = {r["key"]: r for r in Prep(llm, hist, mode, tmo).run([i for i in items if i.meeting < hist.last])}
        return s, hist, items, res, time.time() - t

    store_docs = {s: store.earlier_minutes(conn, asks[s][0]) for s in A.SERIES}
    secs = {}
    with ThreadPoolExecutor(max_workers=2) as pool:
        for s, hist, items, res, took in pool.map(series, A.SERIES):
            secs[s], errors = round(took, 1), errors + hist.read_errors
            for k in usage:
                usage[k] += hist.usage[k]
            names = [asks[s][1][m["id"]] for m in hist.meetings]
            mine = [g for g in gold["items"] if (g.get("meeting") or "T" + g["id"][1]).lstrip("T")[0] == s]
            got = match(items, mine, names)
            for g in mine:
                r = res.get(got.get(g["id"]))
                rows.append({"id": g["id"], "kind": g["kind"], "gold": g["status"], "also": g.get("also", []), "tag": g.get("tag"),
                             "got": r and r["status"], "text": r and r["text"], "calls": r and r["calls"], "evidence": r and [[e["meeting"], e["seq"]] for e in r["evidence"]],
                             "reason": r and r["reason"], "agenda": r and r["agenda"], "steps": r and r["steps"]})
            extra += [{"series": s, "text": r["text"], "got": r["status"]} for k, r in res.items() if k not in got.values()]
    cost = ((llm.new_in + (0 if echo else usage["in"])) * A.PRICE_IN + (llm.new_out + (0 if echo else usage["out"])) * A.PRICE_OUT) / 1e6
    n = max(1, sum(r["calls"] is not None for r in rows) + len(extra))
    doc = {"mode": mode, "sample": sample, "provider": provider if mode != "links" else "none", "model": raw.model if mode != "links" else None,
           "prompt": PROMPT_VERSION, "ran_at": datetime.now().isoformat(timespec="seconds"), "seconds": round(time.time() - t0), "series_seconds": secs,
           "score": score(rows), "llm": {"calls": llm.all_calls, "new": llm.new_calls, "in": llm.all_in, "out": llm.all_out, "per_item": round(llm.all_calls / n, 2)},
           "search_llm": usage, "query_read_errors": errors, "cost_usd": 0 if echo else round(cost, 5),
           "cost_if_new_usd": round((llm.all_in * A.PRICE_IN + llm.all_out * A.PRICE_OUT) / 1e6, 5), "rows": rows, "extra": extra}
    out.parent.mkdir(parents=True, exist_ok=True)
    if provider != "echo":
        out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in doc["score"].items():
        print(k, v)
    print({k: doc[k] for k in ("mode", "sample", "provider", "seconds", "llm", "search_llm", "query_read_errors", "cost_usd", "cost_if_new_usd")})
    print("틀림:", [(r["id"], r["gold"], r["got"]) for r in rows if r["got"] not in (r["gold"], *r["also"])])
    print("정답 밖 항목:", [(e["series"], e["text"][:24], e["got"]) for e in extra])
    conn.close()


def report(which):
    docs = [json.load(open(p, encoding="utf-8")) for p in sorted((OUT / which).glob("*.json"))]
    print("| 방식 | 표본 | 상태 | 열림·닫힘 | 잘못 닫음 | 확인 필요 | 할 일 | 미룬 주제 | 항목당 호출 | 비용 $ |\n|---|---|---|---|---|---|---|---|---|---|")
    for d in docs:
        a, t, p = (d["score"][k] for k in ("all", "todo", "topic"))
        print(f"| {d['mode']} ({d['prompt']}) | {d['sample']} | {a['status']}/{a['n']} | {a['open_closed']}/{a['n']} | {a['wrong_close']} | {a['check']} | "
              f"{t['status']}/{t['n']} | {p['status']}/{p['n']} | {d['llm']['per_item'] if d['mode'] != 'links' else 0} | {d['cost_usd']} |")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=MODES)
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--provider", choices=("echo", "openai"), default=None)
    ap.add_argument("--set", dest="which", choices=("dev", "final"), default="dev")
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    if a.report:
        report(a.which)
    elif a.mode == "links":
        run("links", 0, "none", a.which)
    elif a.mode and a.provider:
        run(a.mode, a.sample, a.provider, a.which)
    else:
        ap.error("--mode 와 --provider 가 필요함")
