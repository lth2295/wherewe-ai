"""회의 비서의 도구(agents/desk.py)와 세 방식(agents/secretary.py) 시험. 모델·기록은 가짜, DB 없음. 실행: python wherewe/tests/test_secretary.py"""
import json, pathlib, sys
from datetime import date
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.agents.desk import MAX_CHANGES, Desk, from_doc
from wherewe.agents.secretary import MAX_TURNS, Secretary, calendar

TODAY = date(2027, 2, 1)
TALK = {"1": ["민지: 포스터는 다음에 정해요", "준호: 네"], "2": ["민지: 전단지는 다 돌렸어요", "준호: 냉장고 소리가 커요", "민지: 수리 기사님은 태오가 불러요"]}


def m(i, series, day, status, **kw):
    return {"id": i, "title": f"{i}번 회의", "series": series, "date": day, "status": status, "agendas": [], "decisions": [], "todos": [], "open": [], **kw}


def todo(i, text, owner=None, due=None):
    return {"itemId": i, "text": text, "owner": owner, "due": due}


class Records:
    def __init__(self, boom=False):
        self.boom = boom
        self.meetings = [m(1, "가게", "2027-01-10", "확정", todos=[todo("a", "전단지 돌리기", "민지")], decisions=["2월에 문을 연다"]),
                         m(2, "가게", "2027-01-24", "초안", todos=[todo("b", "간판 달기", "준호", "2027-02-05"), todo("c", "포스터 붙이기")], open=["포스터 붙이기: 담당 미정", "주차: 다루지 못함"]),
                         m(3, "모임", "2027-01-20", "초안", todos=[todo("d", "장소 예약")]), m(4, "모임", "2027-02-08", "예정", agendas=["회비"])]

    def talk(self, mid):
        return [{"seq": i, "text": t} for i, t in enumerate(TALK.get(mid, []), 1)]

    def open_items(self, series):
        if self.boom:
            raise LookupError
        row = lambda kind, text, st, **kw: {"kind": kind, "text": text, "status": st, "meeting": 1, "owner": None, "due": None, "reason": "", **kw}
        return {"items": [row("todo", "전단지 돌리기", "끝남"), row("topic", "포스터 — 다음에 정하기로 했다", "말 없음")], "meetings": [{"n": 1, "id": 1}, {"n": 2, "id": 2}], "left": 0}


def desk(request="", **kw):
    return Desk(Records(**kw), request, TODAY)


def bad(d, name, word, **args):
    before = json.dumps(d.changes)
    res, why = d.call(name, args)
    assert res is None and word in why, (name, args, why)
    assert json.dumps(d.changes) == before, "거절한 것은 쌓이지 않아야 한다"


class Script:
    """미리 정한 답을 차례로 준다. 떨어지면 마지막 답을 되풀이한다."""
    def __init__(self, *outs):
        self.outs, self.seen = list(outs), []

    def generate(self, system, user, timeout):
        self.seen.append((system, user))
        o = self.outs.pop(0) if len(self.outs) > 1 else self.outs[0]
        if isinstance(o, Exception):
            raise o
        class R: pass
        r = R(); r.text = o if isinstance(o, str) else json.dumps(o, ensure_ascii=False); return r


def calls(*cs):
    return {"calls": [{"tool": t, "args": a} for t, a in cs]}


NEW = dict(title="정하기", date="2027-02-05", agendas=["포스터 붙이기", "장소 예약"])


def test_from_doc():
    got = from_doc([{"title": "1. 결정 사항", "items": [{"id": "x", "text": "연다"}]}, {"title": "2. 할 일", "items": [{"id": "y", "text": " 사기 ", "owner": "", "due": "금요일"}, {"id": "z", "text": ""}]},
                    {"title": "3. 미완료 안건", "items": [{"id": "w", "text": "회비: 못 다룸"}]}, {"title": "기타", "items": [{"id": "v", "text": "표시한 일", "isTodo": True}, {"id": "u", "text": "잡담"}]}])
    assert got == {"decisions": ["연다"], "todos": [todo("y", "사기", None, "금요일"), todo("v", "표시한 일")], "open": ["회비: 못 다룸"]}, got


def test_reads():
    d = desk()
    assert len(d.call("list_meetings", {})[0]) == 4 and len(d.call("list_meetings", {"series": "가게"})[0]) == 2
    assert d.call("get_meeting", {"meeting": 2})[0]["todos"][1] == {"id": "t2", "text": "포스터 붙이기", "owner": None, "due": None}
    assert "2번 회의(가게" in d.call("search", {"query": "냉장고 소리"})[0][0]
    assert d.call("search", {"query": "우주선"})[0] == ["찾은 것이 없어요. 다른 말로 찾아보세요"]
    assert d.call("read_lines", {"meeting": "2", "from": 2, "to": 9})[0] == ["2. 준호: 냉장고 소리가 커요", "3. 민지: 수리 기사님은 태오가 불러요"]
    bad(d, "read_lines", "줄 번호", meeting="2")
    assert all(d.call("get_meeting", {"meeting": x})[0]["id"] == "2" for x in ("2번 회의", "2번", " 2 ", 2)), "찾기 결과에 보이는 이름 그대로 불러도 된다"
    bad(d, "get_meeting", "없어요", meeting="99")
    bad(d, "drop_table", "쓸 수 없는", x=1)
    bad(d, "get_meeting", "인자", wrong=1)
    bad(d, "search", "비어", query="!!")


def test_open_items():
    got = desk().call("open_items", {"series": "가게"})[0]
    assert got["closed"] == ["전단지 돌리기"], "끝난 것은 이름만"
    assert [(o["text"], o["status"], o["from"]) for o in got["open"]] == [("포스터", "말 없음", "1"), ("간판 달기", "처음 확인", "2"), ("포스터 붙이기", "처음 확인", "2"), ("주차: 다루지 못함", "처음 확인", "2")], got
    bad(desk(), "open_items", "모임이 없어요", series="없는 모임")
    bad(desk(boom=True), "open_items", "직접 확인", series="가게")


def test_create():
    d = desk()
    res = d.call("create_meeting", {**NEW, "agendas": ["포스터 붙이기", "", "포스터 붙이기", "장소 예약"], "series": None})[0]
    assert res["meeting"] == "new1" and d.changes[0]["agendas"] == ["포스터 붙이기", "장소 예약"], "빈 안건·같은 안건은 뺀다"
    d.call("add_agenda", {"meeting": "new1", "title": "회비"})
    assert len(d.changes) == 1 and d.changes[0]["agendas"][-1] == "회비", "방금 만든 회의의 안건은 만들기 제안 하나에 모은다"
    bad(d, "create_meeting", "지난 날", **{**NEW, "date": "2027-01-31"})
    bad(d, "create_meeting", "YYYY", **{**NEW, "date": "금요일"})
    bad(d, "create_meeting", "모임이 없어요", **NEW, series="없는 모임")
    bad(d, "create_meeting", "이미 있어요 (4번", **{**NEW, "date": "2027-02-08"}, series="모임")
    bad(d, "create_meeting", "목록", **{**NEW, "agendas": []})
    bad(d, "add_agenda", "예정된 회의에만", meeting="2", title="가")
    bad(d, "add_agenda", "이미 있는", meeting="4", title="회비")


def test_edit_and_cancel():
    d = desk("포스터는 은비가 하기로 했어")
    bad(d, "edit_todo", "확정", meeting="1", todo="t1", owner="은비")
    bad(d, "edit_todo", "없는 이름", meeting="2", todo="t2", owner="하준")
    bad(d, "edit_todo", "없어요", meeting="2", todo="t9", owner="은비")
    bad(d, "edit_todo", "같아요", meeting="2", todo="t1", due="2027-02-05")
    d.call("edit_todo", {"meeting": 2, "todo": "t2", "owner": "은비"})
    d.call("edit_todo", {"meeting": "2", "todo": "포스터 붙이기", "due": "2027-02-06"})
    assert len(d.changes) == 1 and d.changes[0] == {"id": "c1", "do": "edit_todo", "meeting": "2", "todo": "t2", "itemId": "c", "text": "포스터 붙이기",
                                                    "before": {"owner": None, "due": None}, "owner": "은비", "due": "2027-02-06"}, d.changes
    bad(d, "add_todo", "없는 이름", meeting="2", text="냉장고 고치기", owner="태오")
    d.call("read_lines", {"meeting": "2", "from": 1, "to": 3})
    assert d.call("add_todo", {"meeting": "2", "text": "냉장고 고치기", "owner": "태오"})[0], "기록에서 읽은 이름은 쓸 수 있다"
    d.call("create_meeting", NEW)
    d.call("add_agenda", {"meeting": "4", "title": "장소"})
    for c in ("c1", "c2", "c3", "c4"):
        assert d.call("cancel_change", {"change": c})[0], c
    assert d.changes == [] and "new1" not in d.m and d.m["4"]["agendas"] == ["회비"] and d.m["2"]["todos"][1]["owner"] is None and len(d.m["2"]["todos"]) == 2
    bad(d, "cancel_change", "없어요", change="c1")


def test_change_limit():
    d = desk()
    for i in range(MAX_CHANGES):
        d.call("add_todo", {"meeting": "2", "text": f"일 {i}"})
    bad(d, "add_todo", "까지만", meeting="2", text="하나 더")


def test_calendar():
    c = calendar(date(2027, 2, 3))
    assert "2027-02-03 수요일" in c and "이번 주: 월 2027-02-01" in c and "다음 주: 월 2027-02-08" in c


def test_agent_reacts():
    """거절당하면 까닭을 보고 다른 도구를 쓴다"""
    d = desk()
    llm = Script(calls(("create_meeting", {**NEW, "date": "2027-02-08", "series": "모임"})), calls(("add_agenda", {"meeting": "4", "title": "장소 예약"})), {"final": "예정된 회의에 넣었어요"})
    log = []
    res = Secretary(llm, d, log=lambda *a: log.append(a)).run("부탁")
    assert res == {"final": "예정된 회의에 넣었어요", "stop": "finished"} and [c["do"] for c in d.changes] == ["add_agenda"]
    assert "거절: 모임 모임의 2027-02-08 회의는 이미 있어요" in llm.seen[1][1] and log[0][3] and log[1][3] is None


def test_agent_ends_with_last_change():
    """바꾸기가 다 되고 final 이 같이 오면 거기서 끝낸다. 읽기나 거절이 섞이면 결과를 보여 주고 다시 묻는다"""
    both = lambda *cs: {**calls(*cs), "final": "넣었어요"}
    add = ("add_agenda", {"meeting": "4", "title": "장소 예약"})
    llm = Script(both(add))
    assert Secretary(llm, desk()).run("부탁") == {"final": "넣었어요", "stop": "finished"} and len(llm.seen) == 1
    for extra in (("get_meeting", {"meeting": "2"}), ("add_agenda", {"meeting": "99", "title": "가"})):
        llm = Script(both(add, extra), {"final": "보고 끝냄"})
        assert Secretary(llm, desk()).run("부탁")["final"] == "보고 끝냄" and len(llm.seen) == 2
    llm = Script(both(("create_meeting", NEW), ("create_meeting", {**NEW, "title": "둘"})), {"final": "둘 다 맞아요"})
    assert Secretary(llm, desk()).run("두 개")["final"] == "둘 다 맞아요" and len(llm.seen) == 2, "새 회의가 둘이면 그래도 한 번 되묻는다"


def test_agent_asks_back_once():
    d = desk()
    llm = Script(calls(("create_meeting", NEW), ("create_meeting", {**NEW, "title": "둘"})), {"final": "끝"}, calls(("cancel_change", {"change": "c2"})), {"final": "하나로 모았어요"})
    assert Secretary(llm, d).run("하나만")["final"] == "하나로 모았어요" and len(d.changes) == 1
    d = desk()
    llm = Script(calls(("create_meeting", NEW), ("create_meeting", {**NEW, "title": "둘"})), {"final": "둘 다 맞아요"})
    assert Secretary(llm, d).run("두 개")["final"] == "둘 다 맞아요" and len(d.changes) == 2 and len(llm.seen) == 3


def test_agent_limits():
    llm = Script("말로 답함")
    assert Secretary(llm, desk()).run("부탁") == {"final": None, "stop": "turn_limit"} and len(llm.seen) == MAX_TURNS and "마지막 차례" in llm.seen[-1][1]
    llm = Script(TimeoutError(), {"final": "됐어요"})
    assert Secretary(llm, desk()).run("부탁")["final"] == "됐어요", "모델 오류는 한 번 더"
    try:
        Secretary(Script(RuntimeError("상한")), desk()).run("부탁")
        raise AssertionError("상한은 바로 올라와야 한다")
    except RuntimeError:
        pass


def test_fixed():
    d = desk()
    llm = Script({"meetings": ["2", "99"], "open_items": ["가게"]}, {"actions": [{"tool": "create_meeting", "args": NEW}, {"tool": "get_meeting", "args": {"meeting": "2"}}], "final": "만들었어요"})
    assert Secretary(llm, d, "fixed").run("포스터 모아 줘")["final"] == "만들었어요" and len(llm.seen) == 2 and len(d.changes) == 1
    assert "[open_items 가게]" in llm.seen[1][1] and "[get_meeting 99]\n거절" in llm.seen[1][1] and "포스터 붙이기" in llm.seen[0][1]
    assert Secretary(Script("엉뚱한 답"), desk(), "fixed").run("부탁")["stop"] == "no_answer"


def test_plan_all():
    d = desk()
    llm = Script({"actions": [{"tool": "edit_todo", "args": {"meeting": "2", "todo": "t2", "owner": "태오"}}], "final": "됨"})
    Secretary(llm, d, "plan_all").run("부탁")
    assert len(llm.seen) == 1 and "냉장고 소리" in llm.seen[0][1] and d.changes[0]["owner"] == "태오", "기록 전부를 읽었으므로 발언 속 이름도 쓸 수 있다"


if __name__ == "__main__":
    fns = [f for n, f in list(globals().items()) if n.startswith("test_")]
    for f in fns:
        f()
    print(f"ok: 회의 비서 도구·세 방식 ({len(fns)}개)")
