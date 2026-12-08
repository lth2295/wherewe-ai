"""회의 RAG 단위 만들기·질문 읽기 시험 (DB·모델 없음). 실행: python wherewe/tests/test_meeting_rag.py"""
import pathlib, sys
from datetime import date
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.meeting_rag.index import Found, _merge_talk         # noqa: E402
from wherewe.meeting_rag.query import parse                     # noqa: E402
from wherewe.meeting_rag.rewrite import clean                   # noqa: E402
from wherewe.meeting_rag.units import meeting_units, topic_of   # noqa: E402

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

print("회의 RAG 시험 통과 (회의록 단위, 미완료 합치기, 맞장구 빼기, 앞뒤 문맥, 회의 순서·날짜·사람·종류 읽기, 발언 합치기, 다시 쓴 질문 정리)")
