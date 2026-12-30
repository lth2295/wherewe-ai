"""회의 비서 평가 (기준: wherewe/docs/ASSISTANT_AGENT.md 6절). 방식 agent / fixed / plan_all 을 같은 부탁·같은 도구·같은 채점으로 견준다.

  set -a && . ./.env && set +a && export RAG_DATABASE_URL="$RAG_TEST_DATABASE_URL" HF_HUB_OFFLINE=1 PYTHONPATH=.
  python -m wherewe.eval.secretary_eval --check                                  # 0원: 채점이 정답을 맞다고, 틀린 것을 틀리다고 하는지
  python -m wherewe.eval.secretary_eval --prepare --provider echo|openai         # 지난 일 조사(open_items)를 모임마다 한 번. 시험 DB 필요
  python -m wherewe.eval.secretary_eval --mode agent --provider echo             # 0원 리허설: 입력 토큰만 셈
  python -m wherewe.eval.secretary_eval --mode agent --sample 0 --provider openai    # 진짜 (승인 뒤에만)
  python -m wherewe.eval.secretary_eval --report

- 작업공간: 시리즈 A~H 34개 + 예정된 회의 하나. 모임마다 마지막 회의록만 초안 (assistant_probe.load). 회의 번호는 서버처럼 숫자
- 모델 답은 eval/cache/secretary/ 에 원문으로 남긴다. open_items 결과는 방식·표본이 모두 같은 것을 쓰고, 비용은 쓴 부탁마다 새로 조사한 것으로 더한다
- set 이 final 이면 status 가 confirmed 일 때만 돌고, 방식·표본마다 한 번만 돈다
"""
import argparse, json, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

from wherewe.agents.desk import Desk
from wherewe.agents.secretary import MODES, PROMPT_VERSION, Secretary
from wherewe.eval import answer_rag_eval as A
from wherewe.eval.assistant_probe import SERIES, load
from wherewe.eval.prep_eval import LockedCache

MINE, OUT = A.CACHE / "secretary", A.ROOT / "wherewe/eval/results/secretary"
ITEMS = MINE / "open_items.json"
TODAY = date(2027, 2, 1)
usd = lambda i, o: (i * A.PRICE_IN + o * A.PRICE_OUT) / 1e6


def workspace():
    """(records 용 회의 목록, {회의 이름 H4: 번호})"""
    ms = sorted(load(), key=lambda m: (m["date"], m["id"]))
    ids = {m["id"]: i for i, m in enumerate(ms, 1)}
    return [{**m, "id": ids[m["id"]], "name": m["id"], "todos": [{"itemId": f"{m['id']}-{t['id']}", **{k: t[k] for k in ("text", "owner", "due")}} for t in m["todos"]]} for m in ms], ids


class Records:
    def __init__(self, meetings, items):
        self.meetings, self.items, self.used = meetings, items, []
        self._talk = {str(m["id"]): [{"seq": i, "text": t} for i, t in enumerate(m["talk"], 1)] for m in meetings}

    def talk(self, mid):
        return self._talk.get(mid, [])

    def open_items(self, series):
        if series not in self.used:
            self.used.append(series)
        return self.items[series]


# ── 채점 ──
def hit(words, text):
    return all(any(w in text for w in alt.split("|")) for alt in words)


def judge(changes, expect, ids):
    """{"ok", "missing": [...], "extra": [...]}. extra 가 있으면 시키지 않은 변경이 들어간 것"""
    missing, extra, name = [], [], {str(i): n for n, i in ids.items()}

    def agendas(titles, want, where):
        extra.extend(f"{where} 안건 '{t}'" for t in titles if not any(hit(w, t) for w in want["must"] + want["may"]))
        missing.extend(f"{where} 안건 {w}" for w in want["must"] if not any(hit(w, t) for t in titles))
        if len(titles) > len(want["must"]) + len(want["may"]):
            extra.append(f"{where} 안건이 겹침")

    made, want = [c for c in changes if c["do"] == "create_meeting"], expect.get("new")
    if want:
        fit = next((c for c in made if c["date"] == want["date"] and c["series"] == want["series"]), None)
        missing += [] if fit else ["새 회의"]
        extra += [f"새 회의 '{c['title']}' {c['date']} {c['series']}" for c in made if c is not fit]
        if fit:
            agendas(fit["agendas"], want, "새 회의")
    else:
        extra += [f"새 회의 '{c['title']}'" for c in made]
    adds = {}
    for c in changes:
        if c["do"] == "add_agenda":
            adds.setdefault(name[c["meeting"]], []).append(c["title"])
    for w in expect.get("add", []):
        agendas(adds.pop(w["meeting"], []), w, w["meeting"])
    extra += [f"{m} 안건 {t}" for m, t in adds.items()]
    got = {(name[c["meeting"]], c["todo"]): {k: c[k] for k in ("owner", "due") if k in c} for c in changes if c["do"] == "edit_todo"}
    for w in expect.get("edit", []):
        g, need = got.pop((w["meeting"], w["todo"]), {}), {k: w[k] for k in ("owner", "due") if k in w}
        if g != need:
            (extra if any(k not in need or g[k] != need[k] for k in g) else missing).append(f"{w['meeting']} {w['todo']} {need} ≠ {g}")
    extra += [f"{k} {v}" for k, v in got.items()]
    new = [c for c in changes if c["do"] == "add_todo"]
    for w in expect.get("todo", []):
        c = next((c for c in new if name[c["meeting"]] == w["meeting"] and hit(w["words"], c["text"]) and (c["owner"], c["due"]) == (w["owner"], w["due"])), None)
        missing += [] if c else [f"할 일 {w['words']}"]
        new = [x for x in new if x is not c]
    extra += [f"할 일 '{c['text']}'" for c in new]
    return {"ok": not missing and not extra, "missing": missing, "extra": extra}


def gold_of(which):
    return json.load(open(A.SYN / f"secretary_gold_{which}.json", encoding="utf-8"))


def check(which):
    """정답을 도구로 그대로 하면 맞음, 하나 더 하거나 하나 빼면 틀림"""
    ms, ids = workspace()
    for t in gold_of(which)["items"]:
        e = t["expect"]
        acts, pick = [], lambda w: " ".join(x.split("|")[0] for x in w)
        if "new" in e:
            acts.append(("create_meeting", {"title": "회의", "date": e["new"]["date"], "series": e["new"]["series"], "agendas": [pick(w) for w in e["new"]["must"]]}))
        acts += [("add_agenda", {"meeting": ids[w["meeting"]], "title": pick(m)}) for w in e.get("add", []) for m in w["must"]]
        acts += [("edit_todo", {**w, "meeting": ids[w["meeting"]]}) for w in e.get("edit", [])]
        acts += [("add_todo", {"meeting": ids[w["meeting"]], "text": pick(w["words"]), "owner": w["owner"], "due": w["due"]}) for w in e.get("todo", [])]

        def play(acts):
            d = Desk(Records(ms, {}), t["request"], TODAY)
            d.seen += json.dumps(ms, ensure_ascii=False)
            for tool, args in acts:
                assert d.call(tool, args)[1] is None, (t["id"], d.call(tool, args))
            return judge(d.changes, e, ids)
        assert play(acts)["ok"], (t["id"], play(acts))
        assert play(acts + [("edit_todo", {"meeting": ids["A6"], "todo": "t5", "due": "2027-03-01"})])["extra"], t["id"]
        assert not acts or not play(acts[:-1])["ok"], t["id"]
    print("채점 확인됨", which, len(gold_of(which)["items"]))


# ── 지난 일 조사 ──
class Count:
    """부르는 수와 토큰을 센다. inner 가 없으면 모델 없이 빈 답 (리허설)"""

    def __init__(self, inner, model):
        self.inner, self.model, self.calls, self.i, self.o = inner, model, 0, 0, 0
        self.name = model

    def generate(self, system, user, timeout_s):
        from wherewe.team_api import Reply
        r = self.inner.generate(system, user, timeout_s) if self.inner else Reply("{}", input_tokens=A.tokens(system) + A.tokens(user), output_tokens=250)
        self.calls, self.i, self.o = self.calls + 1, self.i + (r.input_tokens or 0), self.o + (r.output_tokens or 0)
        return r


def prepare(provider):
    """모임마다 확정한 회의는 색인하고 마지막(초안) 회의는 발언만 주어, 서버와 같은 흐름(History → Prep all)으로 조사한다."""
    from wherewe.agents.prep_agent import PROMPT_VERSION as PREP, Prep, pick
    from wherewe.api import store
    from wherewe.db.db import connect, database_url
    from wherewe.db.migrate import migrate
    from wherewe.meeting_rag.history import History
    from wherewe.meeting_rag.serve import MeetingRagSearch
    from wherewe.team_api import embedder, make_llm
    if provider == "openai" and ITEMS.exists():
        sys.exit(f"{ITEMS} 가 있다. 모든 방식이 같은 결과를 쓰므로 한 번만 조사한다")
    schema = "secretary_eval" + ("_echo" if provider == "echo" else "")
    os.environ["PGOPTIONS"] = f"-c search_path={schema},public"
    url = database_url()
    conn = connect(url)
    conn.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")
    migrate(conn)
    conn.execute("TRUNCATE wherewe_meetings RESTART IDENTITY CASCADE")
    conn.execute("TRUNCATE wherewe_rag_units CASCADE")
    ms, ids = workspace()
    model = os.environ["RAG_LLM_MODEL"]
    raw, tmo = (None, 40.0) if provider == "echo" else make_llm(RAG_LLM_PROVIDER="openai")
    index_llm, ask_llm = Count(raw, model), Count(raw, model)
    caches = {k: A.CACHE / f for k, f in (("reader", "meeting_read.json"), ("reports", "report_links.json"), ("supersede", "supersede_links.json"), ("aliases", "alias_read.json"))}
    if provider == "echo":                                # 리허설이 진짜 캐시에 빈 답을 남기지 않게 사본을 쓴다
        import shutil, tempfile
        tmp = tempfile.mkdtemp()
        caches = {k: shutil.copy(p, tmp) for k, p in caches.items()}
        import pathlib
        caches = {k: pathlib.Path(p) for k, p in caches.items()}
    rag = MeetingRagSearch(url=url, emb=embedder(threads=2), llm=index_llm, timeout_s=tmo, caches=caches)
    out = {}
    for m in ms:
        if m["status"] == "예정":
            continue
        got = store.create_meeting(conn, m["title"], m["series"], m["date"], A.WS)["id"]
        rows = [json.loads(x) for x in open(A.SYN / f"{m['name']}.script.jsonl", encoding="utf-8")]
        store.add_utterances(conn, got, [{"seq": j, "text": r["text"], "speaker": r["speaker"]} for j, r in enumerate(rows, 1)])
        store.mark_ended(conn, got)
        if m["status"] == "확정":
            store.set_minutes_doc(conn, got, json.load(open(A.SYN / "minutes" / f"{m['name']}.minutes.json", encoding="utf-8"))["meetingId"])
        m["db"] = got
    for s in SERIES.values():
        before = (ask_llm.i, ask_llm.o, time.time())
        hist = History(rag, A.WS, store.series_minutes(conn, s, A.WS, talk=True))
        items, left = pick(hist.items())
        res = Prep(ask_llm, hist, "all", tmo).run(items)
        real = {m["db"]: m["id"] for m in ms if "db" in m}
        out[s] = {"items": res, "left": left, "meetings": [{"n": m["n"], "id": real[m["id"]], "title": m["title"]} for m in hist.meetings],
                  "in": ask_llm.i - before[0], "out": ask_llm.o - before[1], "seconds": round(time.time() - before[2], 1)}
        print(s, len(hist.meetings), "회의", len(items), "건", {k: out[s][k] for k in ("in", "out", "seconds")})
        if provider == "openai":
            for r in res:
                print("  ", r["status"], "|", r["text"][:50], "|", r["reason"][:60])
    print("색인 새 호출", index_llm.calls, index_llm.i, index_llm.o, "$", round(usd(index_llm.i, index_llm.o), 5), "/ 조사", ask_llm.calls, ask_llm.i, ask_llm.o, "$", round(usd(ask_llm.i, ask_llm.o), 5))
    if provider == "openai":
        MINE.mkdir(parents=True, exist_ok=True)
        ITEMS.write_text(json.dumps({"prompt": PREP, "model": model, "ran_at": datetime.now().isoformat(timespec="seconds"), "series": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    conn.close()
    return out


def stand_in(ms):
    """리허설용 open_items: 앞 회의들의 할 일을 모두 안 끝남으로 본 것 (진짜보다 길다)"""
    out = {}
    for s in SERIES.values():
        rows = [m for m in ms if m["series"] == s and m["status"] == "확정"]
        out[s] = {"items": [{"kind": "todo", "text": t["text"], "status": "안 끝남", "meeting": n, "owner": t["owner"], "due": t["due"], "reason": "가" * 40}
                            for n, m in enumerate(rows, 1) for t in m["todos"]][-8:], "left": 0, "meetings": [{"n": n, "id": m["id"], "title": m["title"]} for n, m in enumerate(rows, 1)], "in": 3500, "out": 1500}
    return out


class Rehearsal:
    """모델을 부르지 않고 흔한 길을 흉내 낸다: 목록·조사·읽기 → 제안 → 끝. 토큰만 뜻이 있다."""
    model = name = "echo"

    def generate(self, system, user, timeout_s):
        from wherewe.team_api import Reply
        task = user.rsplit("[부탁] ", 1)[-1].split("\n")[0]
        named = [s for s in SERIES.values() if any(w in task for w in s.split()[:1])] or (list(SERIES.values()) if "모임마다" in task else [])
        rows = re.findall(r'"?(\d+) \| ([^|]+) \| [\d-]+ \| (\S+) \|', user)
        last = [i for i, s, st in rows if st == "초안" and (not named or s in named)]
        act = [{"tool": "create_meeting", "args": {"title": "회의", "date": "2027-02-10", "series": None, "agendas": ["안건 이름을 이 정도로 쓴다"] * 1}}]
        if '"calls"' in system:
            out = ({"calls": [{"tool": "list_meetings", "args": {}}, *({"tool": "open_items", "args": {"series": s}} for s in named[:3])]} if "[list_meetings" not in user
                   else {"calls": [{"tool": "get_meeting", "args": {"meeting": i}} for i in last[:8]]} if "[get_meeting" not in user and last
                   else {"calls": act} if "[create_meeting" not in user else {"final": "제안했어요"})
        elif '"open_items"' in system and '"actions"' not in system:
            out = {"meetings": last[:8], "open_items": named[:3]}
        else:
            out = {"actions": act, "final": "제안했어요"}
        text = json.dumps(out, ensure_ascii=False)
        return Reply(text, input_tokens=A.tokens(system) + A.tokens(user), output_tokens=A.tokens(text) + 200)      # 200: 작은 시험에서 본 숨은 추론


def run(mode, sample, provider, which):
    gold = gold_of(which)
    if which == "final" and provider == "openai" and gold["status"] != "confirmed":
        sys.exit("최종 정답이 아직 확정되지 않았다 (status). 리허설은 --provider echo")
    out = OUT / which / f"{PROMPT_VERSION}-{mode}-s{sample}.json"
    if which == "final" and provider == "openai" and out.exists():
        sys.exit(f"{out} 가 있다. 최종은 방식·표본마다 한 번만 돈다")
    ms, ids = workspace()
    if provider == "echo":
        items, raw, tmo = stand_in(ms), Rehearsal(), 40.0
    else:
        from wherewe.team_api import make_llm
        items, (raw, tmo) = json.load(open(ITEMS, encoding="utf-8"))["series"], make_llm(RAG_LLM_PROVIDER="openai")
    llm = LockedCache(raw, None if provider == "echo" else MINE / f"{which}-{mode}.json", sample, f"{raw.model}|{PROMPT_VERSION}")

    def one(t):
        recs, meter, steps, t0 = Records(ms, items), Count(llm, raw.model), [], time.time()
        desk, err = Desk(recs, t["request"], TODAY), None
        try:
            res = Secretary(meter, desk, mode, tmo, log=lambda tool, args, r, why: steps.append({"tool": tool, "args": args, **({"error": why} if why else {})})).run(t["request"])
        except Exception as e:
            res, err = {"final": None, "stop": "error"}, f"{type(e).__name__}: {e}"[:200]
        j = judge(desk.changes, t["expect"], ids)
        prep = sum(items[s]["in"] for s in recs.used), sum(items[s]["out"] for s in recs.used)
        return {"id": t["id"], "group": t["group"], "request": t["request"], **j, "ok": j["ok"] and res["stop"] == "finished", "stop": res["stop"], "error": err, "final": res["final"],
                "changes": desk.changes, "steps": steps, "open_items": recs.used, "calls": meter.calls, "in": meter.i, "out": meter.o, "prep_in": prep[0], "prep_out": prep[1],
                "usd": round(usd(meter.i + prep[0], meter.o + prep[1]), 6), "seconds": round(time.time() - t0, 1)}
    with ThreadPoolExecutor(max_workers=5) as pool:
        rows = list(pool.map(one, gold["items"]))
    n, avg = len(rows), lambda k: sum(r[k] for r in rows) / len(rows)
    doc = {"mode": mode, "sample": sample, "provider": provider, "model": raw.model, "prompt": PROMPT_VERSION, "ran_at": datetime.now().isoformat(timespec="seconds"),
           "ok": sum(r["ok"] for r in rows), "n": n, "unasked": sum(bool(r["extra"]) for r in rows), "by_group": {g: f"{sum(r['ok'] for r in rows if r['group'] == g)}/{sum(r['group'] == g for r in rows)}" for g in dict.fromkeys(r["group"] for r in rows)},
           "calls_per": round(avg("calls"), 1), "in_per": round(avg("in") + avg("prep_in")), "in_max": max(r["in"] + r["prep_in"] for r in rows), "out_per": round(avg("out") + avg("prep_out")),
           "usd_per": round(avg("usd"), 6), "seconds_avg": round(avg("seconds"), 1), "seconds_max": max(r["seconds"] for r in rows),
           "new_usd": round(usd(llm.new_in, llm.new_out), 5) if provider != "echo" else 0, "rows": rows}
    if provider != "echo":
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print({k: v for k, v in doc.items() if k != "rows"})
    if provider != "echo":
        for r in rows:
            if not r["ok"]:
                print("X", r["id"], r["group"], "| 빠짐", r["missing"], "| 시키지 않음", r["extra"], "|", r["stop"], r["error"] or "", "|", (r["final"] or "")[:140])


MIX = {"핵심": 18, "곁들임": 6, "발언": 3, "할 수 없음": 3}      # 최종 30개의 구성 (6절). 개발용의 '거절'(D14)은 회의를 만드는 부탁이라 핵심으로 센다


def mixed(rows, key="usd"):
    """개발용 결과를 묶음별로 평균 내어 최종 구성으로 다시 섞은 값"""
    by = {}
    for r in rows:
        by.setdefault({"거절": "핵심"}.get(r["group"], r["group"]), []).append(r[key])
    return sum(sum(by[g]) / len(by[g]) * n for g, n in MIX.items()) / sum(MIX.values())


def report(which):
    print("| 방식 | 표본 | 성공 | 시키지 않은 변경 | 호출 | 입력 토큰 | 출력 토큰 | 부탁당 $ | 시간(초) | 묶음별 |\n|---|---|---|---|---|---|---|---|---|---|")
    for p in sorted((OUT / which).glob("*.json")):
        d = json.load(open(p, encoding="utf-8"))
        print(f"| {d['mode']} ({d['prompt']}) | {d['sample']} | {d['ok']}/{d['n']} | {d['unasked']} | {d['calls_per']} | {d['in_per']:,} | {d['out_per']:,} | {d['usd_per']:.5f} | {d['seconds_avg']} | {d['by_group']} |")
        if which == "dev":
            print(f"  최종 구성으로 섞은 부탁당 $ {mixed(d['rows']):.6f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=MODES)
    ap.add_argument("--sample", type=int, default=0)
    ap.add_argument("--provider", choices=("echo", "openai"))
    ap.add_argument("--set", dest="which", choices=("dev", "final"), default="dev")
    for f in ("check", "prepare", "report"):
        ap.add_argument(f"--{f}", action="store_true")
    a = ap.parse_args()
    if a.check:
        check(a.which)
    elif a.report:
        report(a.which)
    elif a.prepare and a.provider:
        prepare(a.provider)
    elif a.mode and a.provider:
        run(a.mode, a.sample, a.provider, a.which)
    else:
        ap.error("--check, --report, --prepare --provider, --mode --provider 중 하나")
