"""회의 준비 조사 (wherewe/agents/prep_agent.py) 시험. 모델·기록은 가짜, DB 없음. 실행: python wherewe/tests/test_prep_agent.py"""
import json, pathlib, sys
from datetime import date
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.agents.prep_agent import MAX_TURNS, Prep, agenda, pick
from wherewe.meeting_rag.history import Item, _about_todo, _same_topic, todo_name


class Script:
    """미리 정한 답을 차례로 돌려주고 받은 입력을 모아 둔다. 답이 떨어지면 마지막 답을 되풀이한다."""
    def __init__(self, *outs):
        self.outs, self.seen = list(outs), []

    def generate(self, system, user, timeout):
        self.seen.append((system, user))
        o = self.outs.pop(0) if len(self.outs) > 1 else self.outs[0]
        if isinstance(o, Exception):
            raise o
        class R: pass
        r = R(); r.text = o if isinstance(o, str) else json.dumps(o, ensure_ascii=False); return r


TALK = {2: {1: "민지: 지난주 할 일부터요", 2: "준호: 사은품은 업체 두 곳에 물어봤어요", 3: "민지: 네"},
        3: {1: "준호: 답례품은 80개 주문 넣었어요", 2: "민지: 좋아요"}}


class Hist:
    last = 3
    meetings = [{"n": i, "id": i * 10, "title": f"{i}차", "date": f"2027-02-0{i}"} for i in (1, 2, 3)]

    def __init__(self, table=None, boom=False):
        self.table, self.boom, self.queries = table or {}, boom, []

    def search(self, q, after, k=6):
        self.queries.append((q, after))
        if self.boom:
            raise LookupError("검색 실패")
        return self.table.get(q, [])

    def read(self, n, lo, hi):
        return [{"seq": s, "text": t} for s, t in TALK.get(n, {}).items() if lo <= s <= hi]

    def minutes(self, n):
        return "[결정 사항]\n- 없음"


def item(**kw):
    return Item(**{"key": "todo-1", "kind": "todo", "text": "사은품 주문", "meeting": 1, "owner": "준호", "due": date(2027, 2, 5), **kw})


def tool(name, **args):
    return {"tool": name, "args": args}


def end(status, evidence=(), reason="", agenda=""):
    return tool("conclude", status=status, evidence=[list(e) for e in evidence], reason=reason, agenda=agenda)


HIT = [{"meeting": 3, "kind": "talk", "text": "준호: 답례품은 80개 주문 넣었어요", "seqs": [1]}]


def one(mode, llm, hist=None, it=None):
    return Prep(llm, hist or Hist(), mode, workers=1).run([it or item()])[0]


def test_agent_rephrases_and_reads():
    """처음 말로 못 찾으면 다른 말로 찾고, 찾은 줄을 근거로 끝낸다"""
    h = Hist({"답례품 주문": HIT})
    r = one("agent", Script(tool("search_meetings", query="사은품 주문"), tool("search_meetings", query="답례품 주문"),
                            end("끝남", [(3, 1)], "답례품 80개를 주문했다고 했어요")), h)
    assert (r["status"], r["calls"], r["reason"]) == ("끝남", 3, "답례품 80개를 주문했다고 했어요")
    assert r["evidence"] == [{"meeting": 3, "seq": 1, "text": "준호: 답례품은 80개 주문 넣었어요"}]
    assert h.queries == [("사은품 주문", 1), ("답례품 주문", 1)]        # 처음 나온 회의 뒤에서만 찾는다
    assert [s["tool"] for s in r["steps"]] == ["search_meetings", "search_meetings", "conclude"]


def test_agent_rejected_conclusion_continues():
    """보지 않은 줄을 근거로 대면 돌려보내고, 읽은 뒤에는 받는다"""
    llm = Script(end("끝남", [(3, 1)]), tool("read_lines", **{"meeting": 3, "from": 1, "to": 2}), end("끝남", [(3, 1)]))
    r = one("agent", llm)
    assert r["status"] == "끝남" and r["calls"] == 3
    assert "보지 않은 줄" in r["steps"][0]["error"] and "보지 않은 줄" in llm.seen[1][1]


def test_silent_needs_two_searches():
    r = one("agent", Script(end("말 없음"), tool("search_meetings", query="사은품"), end("말 없음"), tool("search_meetings", query="답례품"), end("말 없음")))
    assert r["status"] == "말 없음" and r["calls"] == 5
    r = one("agent", Script(tool("search_meetings", query="사은품"), tool("search_meetings", query="사은품"), end("말 없음")))
    assert r["status"] == "확인 필요"                                       # 같은 말로 두 번은 한 번이다


def test_failed_search_is_not_silent():
    """찾기가 실패한 것을 '말 없음'으로 읽지 않는다 (두 방식 모두)"""
    llm = Script(tool("search_meetings", query="사은품"), tool("search_meetings", query="답례품"), end("말 없음"))
    assert one("agent", llm, Hist(boom=True))["status"] == "확인 필요"
    assert one("fixed", Script({"status": "말 없음", "evidence": []}), Hist(boom=True))["status"] == "확인 필요"
    assert one("fixed", Script({"status": "말 없음", "evidence": []}))["status"] == "말 없음"


def test_evidence_must_be_later():
    """처음 나온 회의의 줄은 근거가 되지 않는다"""
    it = item(meeting=2)
    r = one("agent", Script(tool("read_lines", **{"meeting": 2, "from": 1, "to": 3}), end("끝남", [(2, 2)])), it=it)
    assert r["status"] == "확인 필요" and "뒤 회의" in r["steps"][1]["error"]


def test_turn_limit():
    llm = Script(tool("get_minutes", meeting=2))
    r = one("agent", llm)
    assert r["status"] == "확인 필요" and r["calls"] == MAX_TURNS and "마지막 차례" in llm.seen[-1][1]


def test_bad_answers():
    assert one("agent", Script("글로 답함", end("끝남", [(3, 1)]), tool("read_lines", meeting="셋"), tool("없는 도구"),
                               tool("read_lines", **{"meeting": 3, "from": 1, "to": 1}), end("끝남", [(3, 1)])))["status"] == "끝남"
    r = one("agent", Script(TimeoutError("시간 초과")))
    assert r["status"] == "확인 필요" and r["calls"] == 2                    # 한 번 더 묻고 그만둔다
    assert one("fixed", Script("글로 답함"))["status"] == "확인 필요"
    try:
        one("agent", Script(RuntimeError("호출 상한")))
    except RuntimeError:
        pass
    else:
        raise AssertionError("우리 쪽 중단은 올라와야 한다")


def test_reason_guard():
    """이유에 근거에 없는 숫자나 확정 표현이 있으면 이유만 뺀다"""
    hint = [{"meeting": 3, "seq": 1, "status": "done", "text": TALK[3][1]}]
    r = one("agent", Script(end("끝남", [(3, 1)], "답례품 90개를 주문했어요")), it=item(hints=hint))
    assert r["status"] == "끝남" and r["reason"] == "" and r["notes"]
    assert one("agent", Script(end("끝남", [(3, 1)], "주문이 확정됐어요")), it=item(hints=hint))["reason"] == ""


def test_fixed_uses_hint_neighbours():
    hint = [{"meeting": 2, "seq": 2, "status": "ongoing", "text": TALK[2][2]}]
    llm = Script({"status": "안 끝남", "evidence": [[2, 2]], "reason": "두 곳에 물어봤다고 했어요", "agenda": "사은품 주문"})
    r = one("fixed", llm, it=item(hints=hint))
    assert r["status"] == "안 끝남" and r["calls"] == 1 and "1. 민지: 지난주 할 일부터요" in llm.seen[0][1]


def test_links_and_all():
    hint = [{"meeting": 2, "seq": 2, "status": "ongoing", "text": "가"}, {"meeting": 3, "seq": 1, "status": "done", "text": "나"}]
    assert one("links", None, it=item(hints=hint))["status"] == "끝남" and one("links", None)["status"] == "말 없음"
    llm = Script({"items": [{"id": "i1", "status": "끝남", "evidence": [[3, 1]]}]})
    a, b = Prep(llm, Hist(), "all", workers=1).run([item(), item(key="todo-2")])
    assert a["status"] == "끝남" and b["status"] == "확인 필요" and len(llm.seen) == 1


def test_latest_meeting_item_needs_no_model():
    r = one("agent", Script(RuntimeError("부르면 안 됨")), it=item(meeting=3))
    assert r["status"] == "처음 확인" and r["calls"] == 0


def test_agenda_order_and_pick():
    base = {"agenda": "", "due": None, "owner": "준호", "kind": "todo"}
    rows = [{**base, "key": "a", "text": "이어지는 일", "meeting": 3, "status": "안 끝남"}, {**base, "key": "b", "text": "끝난 일", "meeting": 1, "status": "끝남"},
            {**base, "key": "c", "text": "푸드트럭 — 더 알아봄", "meeting": 1, "status": "말 없음", "kind": "topic"},
            {**base, "key": "d", "text": "포스터", "meeting": 1, "status": "안 끝남", "owner": None, "due": "2027-01-01"}]
    got = agenda(rows, date(2027, 2, 10))
    assert [g["key"] for g in got] == ["d", "c", "a"] and got[0]["tags"] == ["담당 없음", "기한 지남"] and got[1]["title"] == "푸드트럭 정하기"
    many = [item(key=str(i), meeting=i % 3 + 1) for i in range(9)]
    keep, left = pick(many, 4)
    assert left == 5 and len(keep) == 4 and sum(i.meeting == 3 for i in keep) == 3


def test_history_rules():
    assert todo_name("[11월 9일 회의] 미완료: 예산 자료 구하기: 이어서 진행 중") == "예산 자료 구하기"
    assert todo_name("[11월 9일 회의] 할 일: 견적 받기 (담당 은비, 기한 미정) · 미완료") == "견적 받기"
    assert _same_topic("신입 발표 자리", "신입 발표회") and not _same_topic("크리스마스 이벤트", "크리스마스 케이크 예약")
    todos = [item(text="홍보 포스터 만들기", owner=None), item(text="행사 이름 투표 올리기")]
    assert _about_todo("포스터 담당", todos) and not _about_todo("행사 이름", todos)


if __name__ == "__main__":
    n = 0
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f(); n += 1
    print(f"ok {n}")
