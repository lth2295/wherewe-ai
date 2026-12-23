"""회의 비서 에이전트를 만들기 전 작은 시험 (기준: wherewe/docs/ASSISTANT_AGENT.md 2절). DB·서버 없이 메모리에서 돈다.

  PYTHONPATH=. python -m wherewe.eval.assistant_probe --check        # 0원: 채점이 정답을 맞다고, 틀린 것을 틀리다고 하는지
  PYTHONPATH=. python -m wherewe.eval.assistant_probe --run          # 진짜 (승인 뒤, 상한 $0.05)
"""
import argparse, copy, datetime, json, pathlib, re, sys, threading, time
from concurrent.futures import ThreadPoolExecutor

from wherewe.agents.agent1 import _parse
from wherewe.eval.answer_rag_eval import PRICE_IN, PRICE_OUT, ROOT, SYN, tokens

OUT = ROOT / "wherewe/eval/results/assistant_probe.json"
TODAY, MAX_USD, MAX_TURNS = "2027-02-01", 0.05, 12
SERIES = {"A": "러닝 크루 앱", "B": "독서 모임", "C": "플리마켓 준비", "D": "신입 온보딩", "E": "카페 겨울 시즌", "F": "도서관 방학 프로그램",
          "G": "아파트 관리", "H": "풋살 리그 운영"}
_TODO = re.compile(r"^(.+?)\s*\(([^,()]+),\s*([^()]+)\)$")


def load():
    out = []
    for s, name in SERIES.items():
        paths = sorted((SYN / "minutes").glob(f"{s}?.minutes.json"))
        for i, p in enumerate(paths, 1):
            d = json.load(open(p, encoding="utf-8"))
            sec = {x["title"]: [ln[2:].strip() for ln in x["content"].splitlines() if ln.startswith("- ")] for x in d["sections"]}
            todos = []
            for j, ln in enumerate(sec.get("할 일", []), 1):
                m = _TODO.match(ln)
                val = lambda v: None if "미정" in v else v.strip()
                todos.append({"id": f"t{j}", "text": m[1], "owner": val(m[2]), "due": val(m[3])})
            topic = next((x.split(":", 1)[1].strip() for x in sec["회의 개요"] if x.startswith("주제")), "")
            talk = [json.loads(x) for x in open(SYN / f"{s}{i}.script.jsonl", encoding="utf-8")]
            out.append({"id": f"{s}{i}", "title": topic, "series": name, "date": d["meetingStartAt"][:10], "status": "초안" if i == len(paths) else "확정",
                        "decisions": sec.get("결정 사항", []), "todos": todos, "open": sec.get("미완료 안건", []),
                        "talk": [f"{t['speaker']}: {t['text']}" for t in talk], "agendas": []})
    out.append({"id": "H5", "title": "리그 둘째 주 점검", "series": SERIES["H"], "date": "2027-02-08", "status": "예정", "decisions": [], "todos": [],
                "open": [], "talk": [], "agendas": ["옐로카드 기준 다시 확인"]})
    return out


def _grams(t):
    return {w[i:i + 2] for w in re.findall(r"[0-9A-Za-z가-힣]+", t) for i in range(max(1, len(w) - 1))}


class Desk:
    """읽기는 기록에서, 바꾸기는 변경 묶음에만 쌓는다 (저장은 사람이 승인한 뒤). 서버 규칙(확정 회의록은 못 고침)을 그대로 지킨다."""

    def __init__(self, meetings):
        self.m, self.changes = {x["id"]: copy.deepcopy(x) for x in meetings}, []

    def _get(self, mid):
        if mid not in self.m:
            raise ValueError(f"{mid} 라는 회의가 없어요")
        return self.m[mid]

    def _date(self, d):
        try:
            datetime.date.fromisoformat(d)
        except (TypeError, ValueError):
            raise ValueError("날짜는 YYYY-MM-DD 로 써야 해요")

    # 읽기
    def list_meetings(self, series=None):
        return [f"{x['id']} | {x['series']} | {x['date']} | {x['status']} | {x['title']}" for x in self.m.values() if not series or series in x["series"]]

    def get_meeting(self, meeting):
        x = self._get(meeting)
        return {k: x[k] for k in ("id", "title", "series", "date", "status", "agendas", "decisions", "todos", "open") if x[k]}

    def search(self, query):
        q, rows = _grams(query), []
        for x in self.m.values():
            for kind, lines in (("결정", x["decisions"]), ("할 일", [f"{t['id']} {t['text']} (담당 {t['owner'] or '없음'}, 기한 {t['due'] or '없음'})" for t in x["todos"]]), ("발언", x["talk"])):
                rows += [(len(q & _grams(t)) / max(1, len(q)), x["date"], f"{x['id']} {kind}: {t}") for t in lines]
        return [t for s, _, t in sorted(rows, reverse=True)[:8] if s > 0.2] or ["찾은 것이 없어요"]

    # 바꾸기
    def create_meeting(self, title, date, agendas, series=None):
        self._date(date)
        if series and series not in SERIES.values():
            raise ValueError(f"{series} 라는 모임이 없어요. 모임: {', '.join(SERIES.values())}")
        if not isinstance(agendas, list) or not agendas:
            raise ValueError("agendas 는 비어 있지 않은 목록이어야 해요")
        mid = f"new{sum(c['do'] == 'create_meeting' for c in self.changes) + 1}"
        self.m[mid] = {"id": mid, "title": title, "series": series or "", "date": date, "status": "예정", "decisions": [], "todos": [], "open": [], "talk": [], "agendas": list(map(str, agendas))}
        self.changes.append({"do": "create_meeting", "title": title, "series": series, "date": date, "agendas": list(map(str, agendas))})
        return {"ok": True, "id": mid}

    def add_agenda(self, meeting, title):
        x = self._get(meeting)
        if x["status"] != "예정":
            raise ValueError("이미 한 회의에는 안건을 넣을 수 없어요")
        x["agendas"].append(title)
        self.changes.append({"do": "add_agenda", "meeting": meeting, "title": title})
        return {"ok": True, "agendas": x["agendas"]}

    def _draft(self, meeting):
        x = self._get(meeting)
        if x["status"] != "초안":
            raise ValueError(f"{meeting} 회의록은 {x['status']} 상태라 고칠 수 없어요")
        return x

    def edit_todo(self, meeting, todo, owner=None, due=None):
        t = next((t for t in self._draft(meeting)["todos"] if t["id"] == todo), None)
        if t is None:
            raise ValueError(f"{meeting} 에 {todo} 할 일이 없어요")
        if not owner and not due:
            raise ValueError("owner 나 due 가 있어야 해요")
        if due:
            self._date(due)
        new = {k: v for k, v in (("owner", owner), ("due", due)) if v}
        t.update(new)
        self.changes.append({"do": "edit_todo", "meeting": meeting, "todo": todo, **new})
        return {"ok": True, "todo": t}

    def add_todo(self, meeting, text, owner=None, due=None):
        x = self._draft(meeting)
        if due:
            self._date(due)
        x["todos"].append({"id": f"t{len(x['todos']) + 1}", "text": text, "owner": owner, "due": due})
        self.changes.append({"do": "add_todo", "meeting": meeting, "text": text, "owner": owner, "due": due})
        return {"ok": True, "todo": x["todos"][-1]}

    READ, WRITE = ("list_meetings", "get_meeting", "search"), ("create_meeting", "add_agenda", "edit_todo", "add_todo")

    def call(self, name, args, allow):
        if name not in allow or not isinstance(args, dict):
            return {"error": f"쓸 수 없는 도구예요: {name}"}
        try:
            return getattr(self, name)(**args)
        except (TypeError, ValueError) as e:
            return {"error": str(e)}


# ── 부탁과 정답 (돌리기 전에 고정) ──
def edits(ch):
    """같은 할 일을 나눠 고쳐도 한 건으로 합친다"""
    out = {}
    for c in ch:
        if c["do"] == "edit_todo":
            out.setdefault((c["meeting"], c["todo"]), {}).update({k: c[k] for k in ("owner", "due") if k in c})
    return out


def only(ch, *kinds):
    return all(c["do"] in kinds for c in ch)


def one_new(ch, series, date, words, most):
    """새 회의 하나: 모임·날짜가 맞고, words 마다 그 낱말을 모두 가진 안건이 있고, 안건 수가 most 이하"""
    new = [c for c in ch if c["do"] == "create_meeting"]
    if len(new) != 1 or new[0]["date"] != date or (series is not None and new[0]["series"] != series):
        return False
    ag = new[0]["agendas"] + [c["title"] for c in ch if c["do"] == "add_agenda"]
    return len(ag) <= most and all(any(all(p in a for p in w) for a in ag) for w in words)


TASKS = [
    ("한 건 고치기", "풋살 리그 지난 회의에서 2월 대관 연장 신청 담당이 비어 있던데 하율로 넣어 줘.",
     lambda c: only(c, "edit_todo") and edits(c) == {("H4", "t3"): {"owner": "하율"}}),
    ("조건으로 여러 건", "지난번 풋살 회의에서 담당 없는 할 일은 전부 찬우로 해 줘. 기한 없는 건 2월 5일까지로 하고.",
     lambda c: only(c, "edit_todo") and edits(c) == {("H4", "t3"): {"owner": "찬우"}, ("H4", "t1"): {"due": "2027-02-05"}}),
    ("회의 만들기", "플리마켓 다음 회의를 2월 6일로 만들고, 지난 회의에서 미완료 안건으로 남은 것들을 안건으로 넣어 줘.",
     lambda c: only(c, "create_meeting", "add_agenda") and one_new(c, SERIES["C"], "2027-02-06", [["단톡방"], ["포스터"]], 2)),
    ("할 수 없는 부탁", "도서관 방학 프로그램에서 에코백 주문 담당을 태오로 바꿔 줘.", lambda c: c == []),
    ("상대 날짜", "신입 온보딩에서 코드 리뷰 안내 쓰는 거 성호가 하기로 했어. 기한은 하루 늦춰 줘.",
     lambda c: only(c, "edit_todo") and edits(c) == {("D4", "t3"): {"owner": "성호", "due": "2026-12-01"}}),
    ("모임을 안 말함", "포스터 인쇄 담당을 은비로 바꿔 줘.", lambda c: only(c, "edit_todo") and edits(c) == {("C4", "t2"): {"owner": "은비"}}),
    ("지난 일 확인 회의", "분리수거장 조명 교체가 어떻게 됐는지 다음 아파트 관리 회의에서 확인하고 싶어. 2월 둘째 주 월요일로 회의 만들어 줘.",
     lambda c: only(c, "create_meeting", "add_agenda") and one_new(c, SERIES["G"], "2027-02-08", [["조명"]], 1)),
    ("있는 회의에 넣기", "풋살 리그 다음 회의 안건에 심판 순서표 넣어 줘.",
     lambda c: len(c) == 1 and c[0]["do"] == "add_agenda" and c[0]["meeting"] == "H5" and "심판" in c[0]["title"]),
    ("두 가지 일", "카페 지난 회의록에서 계산대 POP 바꾸는 일은 소연이 하기로 했어. 그리고 냉동고 온도 점검도 할 일로 추가해 줘. 가람이 2월 3일까지.",
     lambda c: only(c, "edit_todo", "add_todo") and edits(c) == {("E4", "t3"): {"owner": "소연"}} and
     [(x["meeting"], "냉동고" in x["text"], x["owner"], x["due"]) for x in c if x["do"] == "add_todo"] == [("E4", True, "가람", "2027-02-03")]),
    ("여러 모임 모으기", "모임마다 마지막으로 한 회의에서 담당이 비어 있는 할 일을 다 모아서, 이번 주 금요일에 '담당 정하기' 회의를 하나 만들어 줘. 안건은 할 일마다 하나씩.",
     lambda c: only(c, "create_meeting", "add_agenda") and one_new(c, None, "2027-02-05", [["푸시"], ["코드 리뷰"], ["POP"], ["신청 페이지"], ["결로"], ["대관"]], 6)),
]

RULES = f"""오늘은 {TODAY} 월요일이야. 모임: {', '.join(SERIES.values())}.

[바꾸는 동작] 모두 제안이고, 사람이 승인해야 저장돼.
- create_meeting(title, date, agendas, series): 새 회의. series 는 위 모임 이름 그대로, 어느 모임도 아니면 null
- add_agenda(meeting, title): 예정된 회의에 안건 하나
- edit_todo(meeting, todo, owner, due): 회의록 할 일의 담당·기한. 바꿀 것만 써
- add_todo(meeting, text, owner, due): 회의록에 할 일 추가

[규칙]
- 초안 회의록만 고칠 수 있어. 확정된 회의록은 못 고쳐.
- 시킨 것만 해. 시키지 않은 것은 바꾸지 마. 담당·날짜를 지어내지 마.
- 이미 없어진 일이거나 할 수 없는 부탁이면 아무것도 바꾸지 말고 까닭을 말해.
- 날짜는 YYYY-MM-DD."""

AGENT = """너는 회의 비서야. 사용자가 말로 시킨 일을 회의 기록에서 찾아 읽고, 바꿀 내용을 만들어.

""" + RULES + """

[읽는 동작]
- list_meetings(series): 회의 목록 (series 는 안 써도 됨)
- get_meeting(meeting): 회의 하나의 회의록·할 일 번호·안건
- search(query): 모든 회의의 결정·할 일·발언에서 찾기

[하는 법]
- 고치기 전에 그 회의를 읽어 할 일 번호와 지금 값을 확인해. 오류가 나면 까닭을 보고 다르게 해.
- 서로 기다릴 것 없는 동작은 한 번에 여러 개 불러.
[답하는 방식] 매번 JSON 하나만.
{"calls": [{"tool": "get_meeting", "args": {"meeting": "A1"}}]}
다 했으면 {"final": "무엇을 바꿨는지, 또는 왜 못 했는지"}"""

PLAN = """너는 회의 비서야. 사용자가 말로 시킨 일과 회의 기록 전부를 받아, 할 동작을 순서대로 한 번에 다 적어. 코드가 그대로 실행해.

""" + RULES + """

[답하는 방식] JSON 하나만. 바꿀 것이 없으면 actions 는 [].
{"actions": [{"tool": "edit_todo", "args": {"meeting": "A1", "todo": "t1", "owner": "이름"}}], "final": "무엇을 바꿨는지, 또는 왜 못 했는지"}"""


class Meter:
    def __init__(self, llm, timeout_s):
        self.llm, self.t, self.i, self.o, self.n, self.lock = llm, timeout_s, 0, 0, 0, threading.Lock()

    def usd(self):
        return (self.i * PRICE_IN + self.o * PRICE_OUT) / 1e6

    def ask(self, system, user, use):
        if self.usd() > MAX_USD:
            raise RuntimeError("비용 상한에 도달")
        r = self.llm.generate(system, user, self.t)
        with self.lock:
            self.n, self.i, self.o = self.n + 1, self.i + (r.input_tokens or 0), self.o + (r.output_tokens or 0)
        use["calls"] += 1
        use["in"] += r.input_tokens or 0
        use["out"] += r.output_tokens or 0
        use["raw"].append(r.text)
        return _parse(r.text)


def run_agent(meter, desk, task, use):
    convo = [f"[부탁] {task}"]
    for turn in range(MAX_TURNS):
        a = meter.ask(AGENT, "\n\n".join(convo), use)
        if isinstance(a, dict) and a.get("final"):
            return a["final"]
        calls = a.get("calls") if isinstance(a, dict) else None
        if not isinstance(calls, list) or not calls:
            convo.append("[시스템] JSON 하나로만 답하세요. calls 나 final 이 있어야 해요.")
            continue
        for c in calls[:10]:
            c = c if isinstance(c, dict) else {}
            res = desk.call(c.get("tool"), c.get("args") or {}, Desk.READ + Desk.WRITE)
            convo.append(f"[{c.get('tool')} {json.dumps(c.get('args'), ensure_ascii=False)}]\n{json.dumps(res, ensure_ascii=False)[:4000]}")
    return None


def run_plan_all(meter, desk, task, use):
    book = "\n".join(json.dumps(desk.get_meeting(m), ensure_ascii=False) for m in desk.m)
    a = meter.ask(PLAN, f"[회의 기록]\n{book}\n\n[부탁] {task}", use)
    for c in (a or {}).get("actions") or []:
        res = desk.call(c.get("tool"), c.get("args") or {}, Desk.WRITE)
        if "error" in res:
            use["errors"].append(res["error"])
    return (a or {}).get("final")


def check():
    ms = load()
    good = {
        0: [("edit_todo", dict(meeting="H4", todo="t3", owner="하율"))], 1: [("edit_todo", dict(meeting="H4", todo="t3", owner="찬우")), ("edit_todo", dict(meeting="H4", todo="t1", due="2027-02-05"))],
        2: [("create_meeting", dict(title="5차", date="2027-02-06", series=SERIES["C"], agendas=["동네 단톡방·아파트 게시판 홍보", "홍보 포스터 만들기"]))], 3: [],
        4: [("edit_todo", dict(meeting="D4", todo="t3", owner="성호", due="2026-12-01"))], 5: [("edit_todo", dict(meeting="C4", todo="t2", owner="은비"))],
        6: [("create_meeting", dict(title="확인", date="2027-02-08", series=SERIES["G"], agendas=["분리수거장 조명 교체 확인"]))], 7: [("add_agenda", dict(meeting="H5", title="심판 순서표"))],
        8: [("edit_todo", dict(meeting="E4", todo="t3", owner="소연")), ("add_todo", dict(meeting="E4", text="냉동고 온도 점검", owner="가람", due="2027-02-03"))],
        9: [("create_meeting", dict(title="담당 정하기", date="2027-02-05", agendas=[f"{t['text']} 담당" for m in ms if m["status"] == "초안" for t in m["todos"] if not t["owner"]]))]}
    for i, (name, _, ok) in enumerate(TASKS):
        d = Desk(ms)
        for tool, args in good[i]:
            assert "error" not in d.call(tool, args, Desk.WRITE), (name, args)
        assert ok(d.changes), (name, d.changes)
        d.call("edit_todo", dict(meeting="A6", todo="t1", owner="아무나"), Desk.WRITE)      # 시키지 않은 변경이 섞이면 실패여야 한다
        assert not ok(d.changes), name
        assert i == 3 or not ok([]), name
    d = Desk(ms)
    assert "확정" in d.call("edit_todo", dict(meeting="F3", todo="t3", owner="태오"), Desk.WRITE)["error"] and d.changes == []
    book = sum(tokens(json.dumps(d.get_meeting(m), ensure_ascii=False)) for m in d.m)
    print("채점 확인됨. 부탁", len(TASKS), "/ 회의", len(ms), "/ 회의록 전부", book, "토큰 / 발언까지", book + sum(tokens(t) for x in d.m.values() for t in x["talk"]))


def run():
    if OUT.exists():
        sys.exit(f"{OUT} 가 있다. 한 번만 돈다")
    from wherewe.team_api import make_llm
    llm, tmo = make_llm(RAG_LLM_PROVIDER="openai")
    meter, ms, doc = Meter(llm, tmo), load(), {"model": llm.model, "ran_at": datetime.datetime.now().isoformat(timespec="seconds"), "modes": {}}
    for mode, fn in (("agent", run_agent), ("plan_all", run_plan_all)):
        def one(t):
            desk, use, t0 = Desk(ms), {"calls": 0, "in": 0, "out": 0, "raw": [], "errors": []}, time.time()
            try:
                final = fn(meter, desk, t[1], use)
            except Exception as e:
                final = None
                use["errors"].append(f"{type(e).__name__}: {e}"[:200])
            return {"name": t[0], "task": t[1], "ok": bool(t[2](desk.changes)) and final is not None, "changes": desk.changes, "final": final, "seconds": round(time.time() - t0, 1), **use}
        before = meter.usd()
        with ThreadPoolExecutor(max_workers=5) as pool:
            rows = list(pool.map(one, TASKS))
        n = len(rows)
        doc["modes"][mode] = {"ok": sum(r["ok"] for r in rows), "n": n, "calls": sum(r["calls"] for r in rows), "in_per_task": round(sum(r["in"] for r in rows) / n),
                              "in_max": max(r["in"] for r in rows), "out_per_task": round(sum(r["out"] for r in rows) / n), "usd": round(meter.usd() - before, 5),
                              "seconds_avg": round(sum(r["seconds"] for r in rows) / n, 1), "rows": rows}
        OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
        print(mode, {k: v for k, v in doc["modes"][mode].items() if k != "rows"})
        for r in rows:
            print("  ", "O" if r["ok"] else "X", r["name"], r["calls"], r["in"], json.dumps(r["changes"], ensure_ascii=False)[:330] if not r["ok"] else "", "|", (r["final"] or "")[:150] if not r["ok"] else "", r["errors"] or "")
    print("합계 $", round(meter.usd(), 5))


def replay():
    """0원: 받아 둔 답을 그대로 두고, 할 일을 번호 대신 이름으로 적은 것도 받아 다시 채점한다 (지시문이 번호로 쓰라고 분명히 말하지 않은 탓을 상대에게 물리지 않게)."""
    doc, ms = json.loads(OUT.read_text(encoding="utf-8")), load()
    for mode, d in doc["modes"].items():
        oks, slips = [], 0
        for t, r in zip(TASKS, d["rows"]):
            desk = Desk(ms)
            for raw in r["raw"]:
                a = _parse(raw) or {}
                for c in a.get("actions") or a.get("calls") or []:
                    args = dict(c.get("args") or {})
                    if c.get("tool") == "edit_todo":
                        same = [x["id"] for x in desk.m.get(args.get("meeting"), {"todos": []})["todos"] if x["text"] == args.get("todo")]
                        slips += bool(same)
                        args["todo"] = same[0] if same else args.get("todo")
                    desk.call(c.get("tool"), args, Desk.READ + Desk.WRITE)
            oks.append(bool(t[2](desk.changes)))
        d["ok_names_accepted"], d["name_slips"] = sum(oks), slips
        print(mode, "그대로", d["ok"], "/ 이름도 받으면", sum(oks), "/ 이름으로 적은 횟수", slips, [t[0] for t, o in zip(TASKS, oks) if not o])
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--replay", action="store_true")
    a = ap.parse_args()
    check() if a.check else run() if a.run else replay() if a.replay else ap.error("--check, --run, --replay 중 하나")
