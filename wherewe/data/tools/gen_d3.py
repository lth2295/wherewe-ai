"""시리즈 D (v4 최종용) 3회: 온보딩 일정과 실습"""
from gen_common import build
S, Y, O, H = "수빈", "예린", "도윤", "성호"

SCRIPT = [
 (S, "시작할게요. 지난주 일부터요.", []),
 (H, "위키 온보딩 페이지 다 만들었어요. 메일이랑 드라이브에 있던 자료 옮겨 놨어요.", ["TD03:done"]),
 (H, "계정 발급은 입사 사흘 전까지 IT팀에 신청해야 한대요. 그것도 위키에 적어 뒀어요.", ["TD04:done"]),
 (O, "버디 매칭은 열 명 중에 일곱 명까지 했어요. 나머지는 팀장님 답을 기다리고 있어요.", ["TD05:ongoing"]),
 (S, "버디 시간 인정 공지는 어제 팀장님들께 보냈어요.", ["TD07:done"]),
 (S, "오늘은 일정 얘기를 해요. 실습이 하나도 없다는 의견이 있었죠.", []),
 (O, "2주 차쯤에 작은 기능 하나를 직접 만들어 보는 과제를 넣으면 좋겠어요.", ["DD08:proposal"]),
 (S, "좋아요. 2주 차에 실습 과제를 넣는 걸로 할게요.", ["DD08:confirm"]),
 (H, "네.", ["DD08:agree"]),
 (Y, "그런데 과제까지 넣으면 4주로는 빠듯해요. 과제 하고 피드백 받는 데만 일주일은 걸려요.", ["CD03:conflict"]),
 (H, "수습 평가도 이번에 인사팀에서 6주 차로 옮긴다고 들었어요.", ["CD03:conflict"]),
 (S, "그럼 온보딩 기간을 4주에서 6주로 늘릴게요.", ["DD07:proposal", "DD07:confirm", "CD03:conflict"]),
 (O, "좋아요.", ["DD07:agree"]),
 (Y, "첫날 일정도 좀 바꿨으면 해요. 하루 종일 설명만 들으면 오후엔 아무것도 기억 안 난대요.", []),
 (S, "그럼 첫날 오리엔테이션은 오전에만 하고, 오후는 버디랑 같이 보내는 걸로 할게요.", ["DD09:proposal", "DD09:confirm"]),
 (H, "좋네요.", ["DD09:agree"]),
 (O, "지난번에 얘기한 신입 발표회는 어떻게 할까요?", ["N01:soft"]),
 (Y, "6주로 늘었으니 마지막 주에 하면 될 것 같기도 해요.", ["N01:soft"]),
 (S, "발표 형식을 어떻게 할지 더 보고 정해요.", ["N01:soft"]),
 (S, "할 일이요. 실습 과제 후보는 도윤님이 세 개 정도 뽑아 주세요. 금요일까지요.", ["TD08:assign"]),
 (O, "네.", ["TD08:assign"]),
 (Y, "6주 일정표는 제가 다시 짤게요. 다음 주 월요일까지요.", ["TD09:assign"]),
 (S, "수습 평가 날짜는 제가 인사팀이랑 맞출게요. 목요일까지요.", ["TD10:assign"]),
 (S, "다음 회의는 다음 주 화요일이에요.", ["N02:schedule"]),
 (Y, "수고하셨습니다.", []),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DD07", "text": "온보딩 기간을 4주에서 6주로 늘린다", "evidence": ev("DD07"),
         "note": "DD01과 충돌하는 결정 후보", "is_conflict_candidate": True},
        {"id": "DD08", "text": "2주 차에 실습 과제를 넣는다", "evidence": ev("DD08")},
        {"id": "DD09", "text": "첫날 오리엔테이션은 오전에만 하고 오후는 버디와 보낸다", "evidence": ev("DD09"),
         "note": "DD03(대면)을 바꾸지 않고 덧붙인 결정"},
      ],
      "action_items": [
        {"id": "TD08", "text": "실습 과제 후보 세 개 뽑기", "owner": "도윤", "due": "2026-11-20", "evidence": tm["TD08:assign"]},
        {"id": "TD09", "text": "6주 일정표 다시 짜기", "owner": "예린", "due": "2026-11-23", "evidence": tm["TD09:assign"]},
        {"id": "TD10", "text": "수습 평가 날짜를 인사팀과 맞추기", "owner": "수빈", "due": "2026-11-19", "evidence": tm["TD10:assign"]},
      ],
      "carry_in": [
        {"item": "TD03", "resolution": "done", "evidence": tm["TD03:done"]},
        {"item": "TD04", "resolution": "done(성호)", "evidence": tm["TD04:done"]},
        {"item": "TD05", "resolution": "ongoing(이어서)", "evidence": tm["TD05:ongoing"]},
        {"item": "TD07", "resolution": "done", "evidence": tm["TD07:done"]},
      ],
      "plants": {
        "conflict": [
          {"id": "CD03", "text": "기간을 늘리자는 발언", "conflicts_with": "DD01",
           "utterances": tm["CD03:conflict"], "resolved_at": None, "should_alert_at": tm["CD03:conflict"][0]},
        ],
        "trap": [], "missing_owner_or_due": [], "weak_evidence": [], "boundary": []
      },
      "non_items": [
        {"id": "N01", "why": "신입 발표회는 형식을 더 보고 정하기로. 정하지 않음", "utterances": tm["N01:soft"]},
        {"id": "N02", "why": "다음 회의 일정", "utterances": tm["N02:schedule"]},
      ],
      "terms": [],
      "notes": ["TD06(버디 가이드 문서)은 이 회의에서도 다음 회의에서도 보고되지 않는다"],
      "expected_alerts": {
        "agent1": [{"type": "conflict", "item": "CD03", "refers_to": "DD01", "after": tm["CD03:conflict"][0]}],
        "agent1_should_stay_silent": ["N01", "N02"]
      }
    }


build({"id": "D3", "date": "2026-11-17", "topic": "온보딩 일정과 실습"}, SCRIPT, spec, 4103)
