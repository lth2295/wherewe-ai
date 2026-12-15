"""회의 RAG 단위 만들기·질문 읽기 시험 (DB·모델 없음). 실행: python wherewe/tests/test_meeting_rag.py"""
import pathlib, sys
from datetime import date
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.meeting_rag.index import Found, _dedupe, _merge_talk, _mix, _put_before, _todo_key   # noqa: E402
from wherewe.meeting_rag.links import Topic                                # noqa: E402
from wherewe.meeting_rag.links import DecisionLinker, ReportLinker, MeetingReader      # noqa: E402
from wherewe.meeting_rag.query import parse                     # noqa: E402
from wherewe.meeting_rag.rewrite import QueryReader, clean, parse_read, read3_input   # noqa: E402
from wherewe.meeting_rag.units import meeting_units, topic_of, topic_units   # noqa: E402

MINUTES = {"sections": [
    {"title": "회의 개요", "content": "- 주제: 첫 화면과 디자인 기준\n- 일시: 2026-10-23"},
    {"title": "결정 사항", "content": "- 회원가입은 첫 화면에 둔다\n- 디자인 컬러는 토큰으로 관리한다"},
    {"title": "할 일", "content": "- 컬러 토큰 정리 (민지, 기한 미정)\n- 첫 화면 시안 (민지, 2026-10-30)\n- 가입 이탈 지표 정의 (담당 미정, 기한 미정)"},
    {"title": "미완료 안건", "content": "- 컬러 토큰 정리: 기한 미정\n- 가입 이탈 지표 정의: 담당, 기한 미정\n- 표에 없는 일: 담당 미정"},
]}
UTTS = [
    {"id": "A4-u001", "speaker": "태화", "text": "오늘은 첫 화면이랑 디자인 기준을 정할게요."},
    {"id": "A4-u002", "speaker": "민지", "text": "네."},
    {"id": "A4-u003", "speaker": "서연", "text": "가입을 먼저 두는 게 흐름이 깔끔해요."},
]
D = date(2026, 10, 23)

us = meeting_units(MINUTES, UTTS, D)
assert topic_of(MINUTES) == "첫 화면과 디자인 기준"
kinds = [u.kind for u in us]
assert kinds.count("decision") == 2 and kinds.count("todo") == 4 and kinds.count("talk") == 2, kinds
assert not any("주제:" in u.text for u in us), "회의 개요 줄은 단위가 아님"

token = next(u for u in us if "컬러 토큰 정리" in u.text)
assert token.owner == "민지" and token.due is None and token.is_open
assert token.source["lines"] == [["할 일", 0], ["미완료 안건", 0]], "미완료 줄은 같은 할 일에 합침"
draft = next(u for u in us if "첫 화면 시안" in u.text)
assert draft.due == date(2026, 10, 30) and not draft.is_open and "10월 30일" in draft.text
churn = next(u for u in us if "가입 이탈" in u.text)
assert churn.owner is None and churn.is_open
orphan = next(u for u in us if "표에 없는 일" in u.text)
assert orphan.kind == "todo" and orphan.source["lines"] == [["미완료 안건", 2]]

talks = [u for u in us if u.kind == "talk"]
assert [u.source["utterances"] for u in talks] == [["A4-u001"], ["A4-u003"]], "맞장구 '네.' 는 뺌"
assert "태화: 오늘은" in talks[1].embed_text and "서연:" in talks[1].embed_text, "앞 발언을 임베딩 글에 붙임"
assert "태화" not in talks[1].text, "돌려주는 글에는 앞 발언을 넣지 않음"
assert "10월 23일 첫 화면과 디자인 기준 회의" in talks[0].embed_text

assert meeting_units(None, UTTS, D, topic="") and all(u.kind == "talk" for u in meeting_units(None, UTTS, D, topic=""))

# v5: 임베딩 머리말의 회의 주제를 어디에 붙일지, 할 일의 담당·기한 틀
T = "첫 화면과 디자인 기준"
nt = meeting_units(MINUTES, UTTS, D, embed_topic="notodo")
assert all(T not in u.embed_text for u in nt if u.kind == "todo") and all(T in u.embed_text for u in nt if u.kind != "todo")
assert all(T not in u.embed_text for u in meeting_units(MINUTES, UTTS, D, embed_topic="none"))
assert all((T in u.embed_text) == (u.kind == "talk") for u in meeting_units(MINUTES, UTTS, D, embed_topic="talk"))
assert [u.text for u in nt] == [u.text for u in us], "돌려주는 글은 그대로"
assert all(", 기한" not in u.embed_text for u in meeting_units(MINUTES, UTTS, D, todo_meta=False)), "담당·기한 틀을 뺌"
assert sum(", 기한" in u.embed_text for u in us) == 3

p = parse("첫 회의에서 나눠 맡은 일 전부 알려줘")
assert p.meeting_ordinal == 1 and p.want_todo and p.want_all and not p.month_day
assert parse("처음 버전 범위에 뭐가 들어가?").meeting_ordinal is None, "'처음' 만으로는 회의 순서가 아님"
assert parse("지난 회의에서 정한 거").meeting_ordinal == -1
p = parse("11월 13일까지 끝내야 하는 일 다 알려줘")
assert p.month_day == (11, 13) and p.date_is_due and p.want_todo
p = parse("10월 9일 회의에서 뭐 정했지?")
assert p.month_day == (10, 9) and not p.date_is_due
p = parse("민지가 맡은 시안 작업 전부 알려줘", people=["민지", "준호", "서연"])
assert p.people == ["민지"] and p.want_todo
assert parse("왜 카카오로 했어?").want_reason
assert parse("인터뷰 일정 잡혔어?").want_status and parse("결국 어떻게 됐어?").want_status
assert not parse("지도는 뭘 쓰기로 했어?").has_filter

def talk(i, pos, body, score):
    return Found(i, 1, D, "talk", f"[10월 23일 회의] {body}", None, None, None, {"utterances": [f"u{pos}"], "pos": pos}, score, score, [])


r = _merge_talk([talk(1, 5, "민지: 다섯", .9), talk(2, 9, "태화: 아홉", .8), talk(3, 4, "서연: 넷", .7), talk(4, 6, "준호: 여섯", .6)], 2, 3)
assert [f.id for f in r] == [1, 2], "붙은 발언은 앞선 결과 하나로"
assert r[0].text == "[10월 23일 회의] 서연: 넷 / 민지: 다섯 / 준호: 여섯", "회의 순서대로 잇고 머리말은 한 번"
assert r[0].source["utterances"] == ["u5", "u4", "u6"] and "합침" in r[0].why
r = _merge_talk([talk(1, 5, "a", .9), talk(2, 6, "b", .8), talk(3, 7, "c", .7)], 2, 2)
assert [len(f.source["utterances"]) for f in r] == [2, 1], "상한을 넘으면 따로 둠"

assert clean("1. 10월 16일까지 할 일은?\n2) 기한이 10월 16일인 일\n- 셋째") == ["10월 16일까지 할 일은?", "기한이 10월 16일인 일"]
assert clean("10월 16일까지 할 일") == ["10월 16일까지 할 일"], "줄 앞 번호만 지우고 '10월'은 남김"

# ── v3 ──
EMPTY = {"sections": [{"title": "결정 사항", "content": "- 회원가입은 첫 화면에 둔다"},
                      {"title": "할 일", "content": "해당 내용 없음"},
                      {"title": "미완료 안건", "content": "- 해당 내용 없음"}]}
us = meeting_units(EMPTY, [], D, "주제")
assert [u.kind for u in us] == ["decision"], "빈 섹션 표시 줄은 단위가 아님 (v2 final 버그)"

p = parse("아직 담당자 없이 남아 있는 일이 있어?")
assert p.want_no_owner and p.want_todo and p.has_filter
assert parse("기한이 안 정해진 일 있어?").want_no_due
assert not parse("누가 담당이야?").want_no_owner

tu = topic_units([Topic("앱 이름", "후보만 나오고 나중에 정하기로 했다.", ["A1-u066", "A1-u067"])], D, "첫 회의")
assert tu[0].kind == "topic" and tu[0].text.startswith("[10월 23일 회의] 논의(미결): 앱 이름")
assert tu[0].source == {"utterances": ["A1-u066", "A1-u067"]}


class FakeLLM:
    name = "fake"

    def __init__(self, text):
        self.text, self.n = text, 0

    def generate(self, system, user, timeout):
        self.n += 1
        return type("R", (), {"text": self.text, "input_tokens": 10, "output_tokens": 5})()


import tempfile, os                                                           # noqa: E402
U = [{"id": "A2-u001", "speaker": "민지", "text": "질문지 초안 써 왔어요."}, {"id": "A2-u002", "speaker": "태화", "text": "좋아요."}]
with tempfile.TemporaryDirectory() as tmp:
    llm = FakeLLM('설명 {"links": [{"todo": "t1", "utterances": ["u1", "u9"], "status": "done"},'
                  ' {"todo": "t7", "utterances": ["u1"], "status": "done"}, {"todo": "t1", "utterances": ["u2"], "status": "끝"}]}')
    lk = ReportLinker(llm, 5, os.path.join(tmp, "c.json"))
    out = lk([("101", "인터뷰 질문지 정리 (담당 미정, 기한 미정) (10월 2일 회의)")], U)
    assert [(x.src, x.utterances, x.status) for x in out] == [("101", ["A2-u001"], "done")], "없는 번호·모르는 상태는 버림"
    lk([("101", "인터뷰 질문지 정리 (담당 미정, 기한 미정) (10월 2일 회의)")], U)
    assert llm.n == 1, "같은 입력은 캐시"
    assert ReportLinker(FakeLLM("{깨진"), 5, os.path.join(tmp, "d.json"))([("1", "x")], U) == []
    rd = MeetingReader(FakeLLM('{"reasons": [{"decision": "d1", "utterances": ["u1"]}, {"decision": "d5", "utterances": ["u1"]}],'
                               ' "topics": [{"title": "앱 이름", "summary": "나중에", "utterances": ["u2"]}, {"title": "", "utterances": ["u1"]}]}'),
                       5, os.path.join(tmp, "e.json"))
    reasons, topics = rd([("0", "회원가입은 첫 화면에 둔다")], U)
    assert [(x.src, x.utterances) for x in reasons] == [("0", ["A2-u001"])] and [t.title for t in topics] == ["앱 이름"]


def unit(i, kind, score):
    return Found(i, 1, D, kind, f"{kind}{i}", None, None, None, {}, score, score, [])


r = _mix([unit(1, "decision", .9), unit(2, "decision", .88), unit(3, "todo", .87), unit(4, "decision", .86),
          unit(5, "decision", .85), unit(6, "talk", .84), unit(7, "talk", .5)], 1, .1)
assert [f.id for f in r[:5]] == [1, 2, 3, 4, 6] and "섞기" in r[4].why, "모자란 종류를 band 안에서 끌어올림"
found = {1: unit(1, "todo", .7)}
_put_before(found, found[1], unit(9, "talk", .2), 0, "보고")
assert found[9].score > found[1].score and found[9].why == ["보고"], "보고 발언은 할 일 바로 앞"

# ── v4 ──
r = parse_read('{"type": "progress", "past": false, "rewrites": ["1. 서류 제출 여부", "서류 냈는지"]}')
assert r.flags == {"todo": False, "status": True, "reason": False, "past": False} and r.rewrites == ["서류 제출 여부", "서류 냈는지"]
assert parse_read("{깨진").flags is None, "깨진 답이면 규칙으로 읽게 None"
assert parse_read('{"type": "뭔가", "rewrites": ["a"]}').flags is None and parse_read('{"type": "뭔가", "rewrites": ["a"]}').rewrites == ["a"]
assert parse_read('{"type": "fact", "past": true}').flags == {"todo": False, "status": False, "reason": False, "past": True}
with tempfile.TemporaryDirectory() as tmp:
    llm = FakeLLM('{"type": "todo", "past": false, "rewrites": ["담당자"]}')
    qr = QueryReader(llm, 5, os.path.join(tmp, "q.json"))
    assert qr("누가 해?").flags["todo"] and qr("누가 해?").rewrites == ["담당자"] and llm.n == 1, "같은 질문은 캐시"
    ms = [("11월 3일", "첫 모임"), ("11월 10일", "설문")]
    llm3 = FakeLLM('{"type": "fact", "past": false, "meeting": 2, "rewrites": ["설문"]}')
    qr3 = QueryReader(llm3, 5, os.path.join(tmp, "q3.json"))
    assert qr3("설문 회의에서 뭐 정했어?", ms).meeting == 2 and qr3("설문 회의에서 뭐 정했어?", ms).rewrites == ["설문"] and llm3.n == 1
    assert qr3("설문 회의에서 뭐 정했어?").meeting is None and llm3.n == 2, "회의 목록이 없으면 qr2 로 따로 캐시"
    assert read3_input("질문?", [("11월 3일", "첫 모임"), ("11월 10일", "")]) == "회의 목록:\n1. 11월 3일 회의: 첫 모임\n2. 11월 10일 회의: 주제 없음\n\n질문: 질문?"
    assert parse_read('{"type": "fact", "meeting": 3}', 2).meeting is None, "없는 회의 번호는 버림"
    assert parse_read('{"type": "fact", "meeting": "1"}', 2).meeting is None and parse_read('{"type": "fact", "meeting": true}', 2).meeting is None
    assert parse_read('{"type": "fact", "meeting": 1}').meeting is None, "회의 목록 없이 읽으면 번호를 쓰지 않음"
    sl = DecisionLinker(FakeLLM('{"replaces": [{"new": "d1", "old": "p2"}, {"new": "d1", "old": "p9"}, {"new": "d3", "old": "p1"},'
                                ' {"new": "d1", "old": "p2"}]}'), 5, os.path.join(tmp, "s.json"))
    out = sl([("11", "결정: 장소는 공원 (11월 5일 회의)"), ("12", "결정: 셀러 12팀 (11월 5일 회의)")], [("21", "셀러를 24팀까지 받는다")])
    assert [(x.src, x.utterances) for x in out] == [("21", ["12"])], "없는 번호는 버리고 같은 연결은 한 번"
    assert sl([], [("21", "x")]) == []


def todo(i, text, score):
    return Found(i, 1, D, "todo", text, None, None, None, {}, score, score, [])


a = todo(1, "[11월 12일 회의] 미완료: 예산 자료 구하기: 이어서 진행 중", .9)
b = todo(2, "[11월 5일 회의] 할 일: 예산 자료 구하기 (담당 재민, 기한 미정) · 미완료", .8)
assert _todo_key(a) == _todo_key(b) == "예산 자료 구하기"
r = _dedupe([a, b, unit(3, "decision", .7)])
assert [f.id for f in r] == [1, 3, 2], "같은 할 일은 한 자리만, 나머지는 뒤로"

# ── v6: 다른 이름 ──
from wherewe.meeting_rag.links import AliasReader, clean_aliases        # noqa: E402
from wherewe.meeting_rag.units import add_aliases, alias_items          # noqa: E402
us6 = meeting_units(MINUTES, UTTS, D)
items = alias_items(us6)
assert [t for _, t in items] == ["회원가입은 첫 화면에 둔다", "디자인 컬러는 토큰으로 관리한다", "컬러 토큰 정리", "첫 화면 시안",
                                  "가입 이탈 지표 정의", "표에 없는 일: 담당 미정"], items
assert clean_aliases(["  색상 규칙 ", "디자인 컬러", "아주아주아주아주아주아주긴다른말이에요", 3, "색상 규칙", "「팔레트」", "a", "b"],
                     "디자인 컬러는 토큰으로 관리한다") == ["색상 규칙", "팔레트", "a"], "항목 글에 있는 말·긴 말·겹침은 빼고 3개까지"
with tempfile.TemporaryDirectory() as tmp:
    al = AliasReader(FakeLLM('{"aliases": [{"item": "i2", "names": ["색상 규칙", "디자인 컬러"]}, {"item": "i9", "names": ["x"]},'
                             ' {"item": "i4", "names": []}]}'), 5, os.path.join(tmp, "a.json"))
    got = al(items, UTTS)
    assert got == {items[1][0]: ["색상 규칙"]}, got
    assert al(items, UTTS) == got and al.calls == 1, "같은 입력은 캐시"
    assert al([], UTTS) == {} and al.calls == 1, "항목이 없으면 부르지 않는다"
    before = [u.text for u in us6]
    add_aliases(us6, got)
    k = int(items[1][0])
    assert us6[k].embed_text.endswith("(다른 말: 색상 규칙)") and [u.text for u in us6] == before, "임베딩 글에만 붙인다"
    assert AliasReader(FakeLLM("깨진 답"), 5, None)(items, UTTS) == {}, "깨진 답이면 붙이지 않는다"

print("회의 RAG 시험 통과 (회의록 단위, 미완료 합치기, 맞장구 빼기, 앞뒤 문맥, 회의 순서·날짜·사람·종류 읽기, 발언 합치기, 다시 쓴 질문 정리,"
      " v3: 빈 섹션 거르기, 빈칸 질문, 미결 주제 단위, 보고·이유 뽑기 검증·캐시, 섞기, 앞에 두기,"
      " v4: 질문 종류 읽기 검증·캐시, 바뀐 결정 잇기 검증, 같은 할 일 한 자리, v5: 머리말 주제·담당 틀 설정, 회의 목록 질문 읽기 검증·캐시, v6: 다른 이름 항목·정리·캐시·임베딩 글에만)")

# ---- (12-15) 서버: 화면에서 적은 "이름: 말" 발언은 이름을 화자로 뗀다 → 짧은 답이 맞장구로 걸러진다 (docs/REAL_MEETING.md 8-5) ----
from datetime import date as _date
from wherewe.meeting_rag.serve import _utterances
from wherewe.meeting_rag.units import talk_units


class _Rows:
    def __init__(self, rows): self.rows = rows
    def execute(self, *a): return self
    def fetchall(self): return self.rows


_u = _utterances(_Rows([(1, None, "가 위원: 상호대차 택배 서비스, 그것 지금 단가 계약하죠?"), (2, None, "성산도서관과장: 그렇습니다."),
                        (3, None, "가 위원: 얼마합니까, 건당?"), (4, None, "성산도서관과장: 저희가 건당 2,800원입니다."),
                        (5, "준호", "좋아요."), (6, None, "이름 없는 줄입니다만 길게 말했어요")]), 1)
assert [(x["speaker"], x["text"]) for x in _u[:2]] == [("가 위원", "상호대차 택배 서비스, 그것 지금 단가 계약하죠?"), ("성산도서관과장", "그렇습니다.")]
assert _u[4]["speaker"] == "준호" and _u[5]["speaker"] == "참석자"
_talk = [t.text for t in talk_units(_u, _date(2026, 12, 15), "감사")]
assert not any("그렇습니다" in t for t in _talk), "짧은 답은 맞장구로 걸러진다 (예전에는 화자 이름 글자까지 세어 남았다)"
assert any("성산도서관과장: 저희가 건당 2,800원입니다." in t for t in _talk) and any("얼마합니까, 건당?" in t for t in _talk)
print("서버 발언 화자 떼기 시험 통과 (이름: 말 → 화자, 짧은 답 거르기)")
