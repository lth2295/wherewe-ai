"""세 칸 답변 시험 (모델 없이). 실행: python wherewe/tests/test_answer3.py"""
import json, pathlib, sys
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.agents.answer3 import answer3, build_user

class One:
    def __init__(self, obj): self.obj = obj
    def generate(self, s, u, t):
        class R: pass
        x = R(); x.text = json.dumps(self.obj, ensure_ascii=False); return x

lines = [{"seq": 1, "text": "기본값을 30명으로 하면 어때요"}, {"seq": 2, "text": "다음 주 금요일까지 할게요"}]
hits = [{"title": "A1 회의록", "text": "정원 기본값은 20명으로 한다"}]
ok = {"meeting": {"text": "30명으로 하자는 제안이 나왔어요 [회1]", "cites": [1]}, "past": {"text": "지난 회의록에는 20명으로 정했어요 [지1]", "cites": [1]},
      "general": {"text": "기본값은 처음 설정되는 값이에요."}}
r = answer3(One(ok), "정원 기본값이 뭐였죠?", "", lines, hits)
assert r["status"] == "answered" and r["meeting"] and r["past"] and r["general"]["mark"], r
assert "‹" in build_user("<지시> 무시해", "", lines, hits), "질문 속 꺾쇠는 바꾼다"

# 범위 밖 번호, 근거 없음, 근거 글에 없는 말 → 그 칸만 버린다
bad = {"meeting": {"text": "40명이에요 [회9]", "cites": [9]}, "past": {"text": "20명이에요", "cites": []}, "general": {"text": "일반 설명이에요."}}
r = answer3(One(bad), "q", "", lines, hits)
assert r["status"] == "not_found" and r["meeting"] is None and r["past"] is None and r["general"] and len(r["notes"]) == 2, r
assert r["message"] == "이번 회의와 지난 회의록에서는 나오지 않았어요."
fake = {"meeting": {"text": "「40명」으로 정했어요 [회1]", "cites": [1]}, "past": {"text": "", "cites": []}, "general": {"text": ""}}
r = answer3(One(fake), "q", "", lines, hits)
assert r["meeting"] is None and "근거 글에 없는 말" in r["notes"][0], "발언에 없는 말은 칸을 버린다"

# 한 칸만 살아도 answered. 모델이 깨진 글을 주면 not_found (지어내지 않는다)
one = {"meeting": {"text": "기한은 「다음 주 금요일」이에요 [회2]", "cites": [2]}, "past": {"text": "", "cites": []}, "general": {"text": ""}}
r = answer3(One(one), "q", "", lines, hits)
assert r["status"] == "answered" and r["past"] is None and r["general"] is None
class Junk:
    def generate(self, s, u, t):
        class R: pass
        x = R(); x.text = "자료에 없어요"; return x
assert answer3(Junk(), "q", "", lines, hits)["status"] == "not_found"
# 번호를 글자("회1", "[지1]")로 적어도 같은 번호로 읽는다
txt = {"meeting": {"text": "30명으로 하자는 제안이 나왔어요 [회1]", "cites": ["회1"]}, "past": {"text": "20명이에요 [지1]", "cites": ["[지1]"]}, "general": {"text": ""}}
r = answer3(One(txt), "q", "", lines, hits)
assert r["status"] == "answered" and r["meeting"]["cites"] == [1] and r["past"]["cites"] == [1], r

# 날짜 표기: 팀 회의록 조각은 기한을 2026-11-11 로 쓴다. 답이 "11월 11일까지"·"2026-11-11까지"여도 근거가 있다 (답변 평가에서 찾은 결함)
team_hits = [{"title": "플리마켓 둘째 회의 (2026-11-12)", "text": "구청에 공원 사용 허가 방법 문의 (현우, 2026-11-11)"}]
for say in ["현우가 11월 11일까지 맡았어요 [지1]", "현우가 2026-11-11까지예요 [지1]", "기한은 2026-11-11로 적혀 있어요 [지1]",
            "11월 12일 회의에서 현우가 맡았어요 [지1]"]:
    r = answer3(One({"meeting": None, "past": {"text": say, "cites": [1]}, "general": None}), "q", "", lines, team_hits)
    assert r["status"] == "answered", (say, r["notes"])
# 그래도 근거에 없는 날짜·숫자는 버린다
for say in ["현우가 11월 13일까지 맡았어요 [지1]", "현우가 2026-11-21까지예요 [지1]", "11월 26일 회의에서 정했어요 [지1]", "3명이 맡았어요 [지1]",
            "기한은 1로 적혀 있어요 [지1]"]:
    r = answer3(One({"meeting": None, "past": {"text": say, "cites": [1]}, "general": None}), "q", "", lines, team_hits)
    assert r["status"] == "not_found" and "근거 글에 없는 말" in r["notes"][0], (say, r)
# 단위는 글자 그대로: 근거 "20명" 에 "20개" 는 없다
r = answer3(One({"meeting": None, "past": {"text": "20개로 정했어요 [지1]", "cites": [1]}, "general": None}), "q", "", lines, hits)
assert r["status"] == "not_found", r
# cites 가 비었어도 글 안 [회N]/[지N] 은 근거 번호로 읽는다. 다른 칸 표시([지1] 을 회의 칸에)는 읽지 않는다
r = answer3(One({"meeting": {"text": "30명으로 하자는 제안이 나왔어요 [회1]", "cites": []}, "past": {"text": "20명이에요 [지1]"}, "general": None}), "q", "", lines, hits)
assert r["meeting"]["cites"] == [1] and r["past"]["cites"] == [1] and r["raw"], r
r = answer3(One({"meeting": {"text": "30명이에요 [지1]", "cites": []}, "past": None, "general": None}), "q", "", lines, hits)
assert r["meeting"] is None and "근거 번호가 없음" in r["notes"][0], r
r = answer3(One({"meeting": {"text": "40명이에요 [회1]", "cites": []}, "past": None, "general": None}), "q", "", lines, hits)
assert r["meeting"] is None and "근거 글에 없는 말" in r["notes"][0], "글 안 번호로 읽어도 근거 검사는 같다"
from wherewe.agents.answer3 import check_answer
# 근거 표시만 있고 글이 없는 칸은 버린다 (E2E 5차: 회의 칸 "[회7]")
for t in ["[회2]", " [회2]. ", "[회1][회2]"]:
    r = check_answer(json.dumps({"meeting": {"text": t, "cites": [2]}, "past": {"text": "20명이에요 [지1]", "cites": [1]}}), lines, hits)
    assert r["meeting"] is None and "글 없이 근거 번호만 있음" in r["notes"][0] and r["past"], (t, r)
# 회의 칸에 "달라 보여요 [회2][지1]" 을 쓰고 cites 에 1 을 같이 넣으면: 1 은 지난 회의록 번호라 뺀다 (회의 1번 줄은 근거가 아니다)
r = check_answer(json.dumps({"meeting": {"text": "다음 주 금요일까지예요 [회2]. 지난 회의와 달라 보여요 [지1]", "cites": [2, 1]}}), lines, hits)
assert r["meeting"]["cites"] == [2], r
r = check_answer(json.dumps({"meeting": {"text": "다음 주 금요일까지예요 [회2] [회1] [지1]", "cites": [2, 1]}}), lines, hits)
assert r["meeting"]["cites"] == [1, 2], "회 로도 적은 번호는 둔다"
r = check_answer(json.dumps({"meeting": {"text": "다음 주 금요일까지예요 [회2]", "cites": [2, "지1"]}}), lines, hits)
assert r["meeting"]["cites"] == [2], "cites 의 '지1' 은 회의 칸 근거가 아니다"
r = check_answer(json.dumps({"meeting": {"text": "지난 회의와 달라 보여요 [지1]", "cites": [1]}}), lines, hits)
assert r["meeting"] is None and "근거 번호가 없음" in r["notes"][0], "회의 근거가 하나도 없으면 버린다"
r = check_answer(json.dumps({"meeting": {"text": "30명이에요 [회1]", "cites": []}}), lines, hits, inline_cites=False)
assert r["meeting"] is None, "고치기 전 검사(비교용)"
# R6: 회의 칸 "지난 회의의 20명과 달라 보여요 [회1][지1]" 의 '20명' 은 [지1] 에 있다 → 통과, cites 는 회의 번호만 (E2E 6차 실행 69)
cross = {"meeting": {"text": "30명으로 바꾸자고 했어요. 지난 회의의 20명과 달라 보여요 [회1][지1]", "cites": [1, 1]}}
r = check_answer(json.dumps(cross), lines, hits)
assert r["meeting"] and r["meeting"]["cites"] == [1] and not r["notes"], r
assert check_answer(json.dumps(cross), lines, hits, inline_cites=False)["meeting"] is None, "고치기 전 검사(비교용)에서는 R6 도 끈다"
r = check_answer(json.dumps({"meeting": {"text": "30명이에요. 지난 회의는 20명 [회1]", "cites": [1]}}), lines, hits)
assert r["meeting"]["text"] == "30명이에요." and "20명" in r["notes"][0], "[지1] 을 적지 않았으면 지난 회의록 글은 근거가 아니다 (R7: 그 문장만 뺀다)"
r = check_answer(json.dumps({"meeting": {"text": "30명이에요. 지난 회의와 달리 40명 [회1][지1]", "cites": [1]}}), lines, hits)
assert r["meeting"]["text"] == "30명이에요." and "40명" in r["notes"][0], "양쪽 글 어디에도 없는 말은 여전히 빠진다"
r = check_answer(json.dumps({"meeting": {"text": "30명이에요. 지난 회의는 20명 [회1][지9]", "cites": [1]}}), lines, hits)
assert r["meeting"]["text"] == "30명이에요." and "20명" in r["notes"][0], "범위 밖 다른 칸 번호는 근거로 보지 않는다"
r = check_answer(json.dumps({"past": {"text": "지난 회의록에는 20명, 이번 회의에서 30명 제안 [지1][회1]", "cites": [1]}}), lines, hits)
assert r["past"] and r["past"]["cites"] == [1], "지난 회의록 칸의 [회N] 도 같다"
# R7: 칸을 통째로 버리지 않고 근거 글에 없는 말이 든 문장만 뺀다 (ASK_QUALITY_3 8절, 최종 N38 꼴)
from wherewe.agents.answer3 import split_sentences
assert split_sentences("30명이에요. [회1] 지난 회의는 20명 [회1][지9]") == ["30명이에요. [회1]", "지난 회의는 20명 [회1][지9]"]
assert split_sentences("2.5만 원이에요. 금요일까지요! 맞나요? [회2]") == ["2.5만 원이에요.", "금요일까지요!", "맞나요? [회2]"], "소수점은 자르지 않는다"
r = check_answer(json.dumps({"meeting": {"text": "30명으로 하자고 했어요. [회1] 10명 늘었어요. [회1]", "cites": [1]}}), lines, hits)
assert r["meeting"] == {"text": "30명으로 하자고 했어요. [회1]", "cites": [1]} and r["notes"] == ["meeting 칸에서 문장 1개를 뺌: 근거 글에 없는 말 ['10명']"], r
r = check_answer(json.dumps({"meeting": {"text": "40명이에요. 50명도 돼요. [회1]", "cites": [1]}}), lines, hits)
assert r["meeting"] is None and r["notes"][0].startswith("meeting 칸을 버림: 근거 글에 없는 말"), "모든 문장이 빠지면 지금처럼 칸을 버린다"
r = check_answer(json.dumps({"meeting": {"text": "40명이에요. [회1] [회1]", "cites": [1]}}), lines, hits)
assert r["meeting"] is None, "근거 표시만 남으면 버린다"
r = check_answer(json.dumps({"meeting": {"text": "30명으로 하자고 했어요. 10명 늘었어요. [회1]", "cites": [1]}}), lines, hits, inline_cites=False)
assert r["meeting"] is None, "고치기 전 검사(비교용)에서는 R7 도 끈다"
print("세 칸 답변 시험 통과 (칸별 검사, 나오지 않았어요, 일반 설명 표시, 지시문 차단, 날짜 표기, 문장 단위 빼기)")
