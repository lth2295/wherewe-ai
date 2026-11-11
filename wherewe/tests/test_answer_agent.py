"""질문 답변 에이전트 시험 (모델·검색은 가짜). 실행: python wherewe/tests/test_answer_agent.py"""
import json, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.agents.answer_agent import answer_agent, MAX_SEARCH


class Script:
    """미리 정한 글을 차례로 돌려주고, 받은 입력을 모아 둔다."""
    def __init__(self, *outs):
        self.outs, self.seen = list(outs), []

    def generate(self, system, user, timeout):
        self.seen.append(user)
        o = self.outs.pop(0)
        if isinstance(o, Exception):
            raise o
        class R: pass
        r = R(); r.text = o if isinstance(o, str) else json.dumps(o, ensure_ascii=False); return r


def tool(q, k=5):
    return {"tool": "search_past_minutes", "args": {"query": q, "k": k}}


class Search:
    def __init__(self, table, boom=None):
        self.table, self.calls, self.boom = table, [], boom

    def __call__(self, q, k):
        self.calls.append((q, k))
        if self.boom:
            raise self.boom
        return self.table.get(q, [])


lines = [{"seq": 1, "text": "정원은 30명으로 하면 어때요"}, {"seq": 2, "text": "기한은 다음 주 금요일이에요"}]
H1 = {"doc": 7, "title": "A1 회의록", "text": "정원 기본값은 20명으로 한다"}
H2 = {"doc": 8, "title": "A2 회의록", "text": "베타 사용자는 20명으로 한다"}
ans = {"meeting": {"text": "", "cites": []}, "past": {"text": "지난 회의록에는 20명으로 정했어요 [지1]", "cites": [1]}, "general": {"text": ""}}

# 1) 다른 말로 한 번 더 찾아 답한다: 번호가 이어지고, 두 번째 결과가 근거가 된다
s = Search({"정원": [], "기본값 인원": [H1]})
m = Script(tool("정원"), tool("기본값 인원"), ans)
r = answer_agent(m, "정원이 뭐였죠?", "", lines, s)
assert r["status"] == "answered" and r["past"]["cites"] == [1], r
assert [x["query"] for x in r["searches"]] == ["정원", "기본값 인원"] and [x["new"] for x in r["searches"]] == [0, 1]
assert s.calls == [("정원", 5), ("기본값 인원", 5)]
assert "[지1]" in m.seen[2] and "검색기록" in m.seen[2] and "<검색기록>" not in m.seen[0]

# 2) 같은 조각이 또 나와도 번호가 늘지 않는다 (덮어쓰지도, 중복하지도 않음)
s = Search({"a": [H1], "b": [H1, H2]})
m = Script(tool("a"), tool("b"), ans)
r = answer_agent(m, "q", "", lines, s)
assert [x["new"] for x in r["searches"]] == [1, 1] and "[지2]" in m.seen[2] and "[지3]" not in m.seen[2]

# 3) 찾기 한도: 한도에 닿으면 '지금 답하라'고 알려 주고, 그 뒤 도구 요청은 받지 않는다
s = Search({})
m = Script(*[tool(f"q{i}") for i in range(MAX_SEARCH)], tool("더"), ans)
r = answer_agent(m, "q", "", lines, s)
assert len(s.calls) == MAX_SEARCH and "한도" in m.seen[MAX_SEARCH], (s.calls, m.seen[-1])
assert r["status"] == "answered" or r["status"] == "not_found"
assert len(m.seen) <= MAX_SEARCH + 3, "모델 호출 상한"

# 4) 찾지 않고 바로 답해도 된다 (호출 1번), 검색이 없는 회의는 도구를 안 쓴다 (고정 방식과 같음)
m = Script({"meeting": {"text": "30명 제안은 [회1]", "cites": [1]}, "past": {"text": "", "cites": []}, "general": {"text": ""}})
r = answer_agent(m, "q", "", lines, Search({}))
assert r["status"] == "answered" and r["searches"] == [] and len(m.seen) == 1
m = Script({"meeting": {"text": "30명 제안은 [회1]", "cites": [1]}, "past": {"text": "", "cites": []}, "general": {"text": ""}})
r = answer_agent(m, "q", "", lines, None)
assert r["status"] == "answered" and len(m.seen) == 1 and r["searches"] == []

# 5) 칸 검사는 고정 방식과 같다: 찾은 적 없는 번호, 근거 글에 없는 숫자는 버린다
bad = {"meeting": {"text": "", "cites": []}, "past": {"text": "40명으로 정했어요 [지1]", "cites": [1]}, "general": {"text": ""}}
r = answer_agent(Script(tool("a"), bad), "q", "", lines, Search({"a": [H1]}))
assert r["status"] == "not_found" and r["past"] is None and any("근거 글에 없는 말" in n for n in r["notes"]), r
r = answer_agent(Script(bad), "q", "", lines, Search({}))
assert r["past"] is None and any("범위 밖" in n for n in r["notes"]), "찾지 않은 번호를 근거로 쓰면 버림"

# 6) 검색이 터지면 그때까지 찾은 것으로 답하게 한다 (notes 에 남김). 실패로 끝내지 않는다
s = Search({}, boom=ConnectionError("x"))
m = Script(tool("a"), {"meeting": {"text": "30명 제안은 [회1]", "cites": [1]}, "past": {"text": "", "cites": []}, "general": {"text": ""}})
r = answer_agent(m, "q", "", lines, s)
assert r["status"] == "answered" and any("검색에 실패" in n for n in r["notes"]) and len(s.calls) == 1 and "한도" in m.seen[1], r

# 7) 형식이 깨지면 한 번만 다시 부탁하고, 그래도 안 되면 지어내지 않고 '나오지 않았어요'
good = {"meeting": {"text": "30명 제안은 [회1]", "cites": [1]}, "past": {"text": "", "cites": []}, "general": {"text": ""}}
r = answer_agent(Script("잘 모르겠어요", good), "q", "", lines, Search({}))
assert r["status"] == "answered"
r = answer_agent(Script("음", "음", good), "q", "", lines, Search({}))
assert r["status"] == "not_found" and any("끝내지 못함" in n for n in r["notes"]), r

# 8) 모델이 터지면: 일반 오류는 failed, RuntimeError(호출 상한 등)는 그대로 올린다
r = answer_agent(Script(ValueError("x")), "q", "", lines, Search({}))
assert r["status"] == "failed" and r["errorCode"] == "ValueError"
try:
    answer_agent(Script(RuntimeError("상한")), "q", "", lines, Search({}))
    raise AssertionError("RuntimeError 는 올라와야 함")
except RuntimeError:
    pass
print("질문 답변 에이전트 시험 통과 (다시 찾기, 번호 이어짐, 중복, 한도, 검색 없음, 칸 검사, 검색 오류, 형식 오류, 모델 오류)")
