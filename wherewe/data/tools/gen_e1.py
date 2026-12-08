"""시리즈 E (v5 최종용): 동네 작은 카페의 겨울 시즌 준비 회의. v5 규칙을 고정한 뒤에 만들었다 (docs/RETRIEVAL_EVAL_V5.md)."""
from gen_common import build
J, S, G, Y = "지훈", "소연", "가람", "윤서"

SCRIPT = [
 (J, "오픈 전에 짧게 할게요. 오늘은 겨울 시즌 준비 큰 틀을 잡아요.", []),
 (S, "네, 작년 얘기부터 하면 좋겠어요.", []),
 (J, "먼저 겨울 메뉴 시작일이요. 작년엔 11월 첫 주에 시작했잖아요.", []),
 (G, "11월 초엔 아직 따뜻해서 따뜻한 음료가 거의 안 나갔어요. 재료만 버렸고요.", []),
 (S, "12월 들어서야 찾는 손님이 생겼어요. 그때 시작하는 게 맞을 것 같아요.", ["DE01:proposal"]),
 (J, "그럼 겨울 메뉴는 12월 1일부터 팔게요.", ["DE01:confirm"]),
 (G, "좋아요.", ["DE01:agree"]),
 (J, "메뉴는 뭘로 할까요?", []),
 (G, "뱅쇼랑 유자차요. 작년에 손님들이 제일 많이 찾은 게 그 두 개였어요.", ["DE02:proposal"]),
 (Y, "둘 다 미리 끓여 두거나 청만 있으면 돼서 바쁠 때도 빨리 나가요.", []),
 (J, "그럼 겨울 한정 음료는 뱅쇼랑 유자차 두 가지로 해요.", ["DE02:confirm"]),
 (S, "네.", ["DE02:agree"]),
 (S, "가격은 얼마로 할까요? 지금 라떼가 5천5백 원이에요.", []),
 (G, "한정 메뉴니까 라떼보다 조금 위면 될 것 같아요.", ["DE03:proposal"]),
 (J, "겨울 음료는 한 잔에 6천 원으로 해요.", ["DE03:confirm"]),
 (Y, "네.", ["DE03:agree"]),
 (J, "그리고 평일 마감은 밤 10시에서 9시로 당길게요.", ["DE04:proposal", "DE04:confirm"]),
 (S, "알겠어요.", ["DE04:agree"]),
 (Y, "크리스마스 때 뭔가 이벤트 하면 좋겠어요. 작년엔 아무것도 안 했잖아요.", ["NE01:soft"]),
 (G, "하면 좋은데 그 주는 원래도 바빠서 손이 모자랄 수 있어요.", ["NE01:soft"]),
 (J, "그건 좀 더 보고 정해요.", ["NE01:soft"]),
 (J, "할 일 정할게요. 뱅쇼 레시피는 가람님이 시험해 봐 주세요. 금요일까지요.", ["TE01:assign"]),
 (G, "네, 해 볼게요.", ["TE01:assign"]),
 (Y, "유자청 거래처는 제가 알아볼게요.", ["TE02:assign"]),
 (J, "언제까지 될까요?", []),
 (Y, "몇 군데 연락해 봐야 해서 날짜는 아직 모르겠어요.", ["TE02:nodue"]),
 (S, "영업시간 바뀌는 안내문은 제가 써서 토요일까지 붙일게요.", ["TE03:assign"]),
 (J, "겨울용 컵홀더랑 포장재도 주문해야 해요. 다음 주 금요일까지는 들어와야 하고요.", ["TE04:mention"]),
 (S, "그건 누가 하죠?", []),
 (J, "일단 적어 두고 담당은 나중에 정해요.", ["TE04:defer"]),
 (J, "다음 회의도 월요일 오픈 전이에요.", ["NE02:schedule"]),
 (G, "수고하셨어요.", []),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DE01", "text": "겨울 메뉴는 12월 1일부터 판다", "evidence": ev("DE01")},
        {"id": "DE02", "text": "겨울 한정 음료는 뱅쇼와 유자차 두 가지로 한다", "evidence": ev("DE02")},
        {"id": "DE03", "text": "겨울 음료는 한 잔에 6천 원으로 한다", "evidence": ev("DE03"), "note": "DE02 와 같은 주제(겨울 음료)의 결정"},
        {"id": "DE04", "text": "평일 마감은 밤 10시에서 9시로 당긴다", "evidence": ev("DE04"),
         "note": "이유를 말하지 않고 정한 결정. 이유는 E3 에서 다시 꺼낼 때 나온다"},
      ],
      "action_items": [
        {"id": "TE01", "text": "뱅쇼 레시피 시험", "owner": "가람", "due": "2026-10-09", "evidence": tm["TE01:assign"]},
        {"id": "TE02", "text": "유자청 거래처 알아보기", "owner": "윤서", "due": None, "evidence": tm["TE02:assign"] + tm["TE02:nodue"]},
        {"id": "TE03", "text": "영업시간 변경 안내문 붙이기", "owner": "소연", "due": "2026-10-10", "evidence": tm["TE03:assign"]},
        {"id": "TE04", "text": "겨울용 컵홀더·포장재 주문", "owner": None, "due": "2026-10-16", "evidence": tm["TE04:mention"] + tm["TE04:defer"]},
      ],
      "carry_in": [],
      "plants": {
        "conflict": [], "trap": [],
        "missing_owner_or_due": [
          {"item": "TE02", "missing": ["due"], "should_alert_at": tm["TE02:nodue"][0]},
          {"item": "TE04", "missing": ["owner"], "should_alert_at": tm["TE04:defer"][0]},
        ],
        "weak_evidence": [], "boundary": []
      },
      "non_items": [
        {"id": "NE01", "why": "크리스마스 이벤트는 더 보고 정함. 정하지 않음", "utterances": tm["NE01:soft"]},
        {"id": "NE02", "why": "다음 회의 일정", "utterances": tm["NE02:schedule"]},
      ],
      "terms": [],
      "expected_alerts": {
        "agent1": [
          {"type": "missing_owner_or_due", "item": "TE02", "after": tm["TE02:nodue"][0]},
          {"type": "missing_owner_or_due", "item": "TE04", "after": tm["TE04:defer"][0]},
        ],
        "agent1_should_stay_silent": ["NE01", "NE02"]
      }
    }


build({"id": "E1", "date": "2026-10-05", "topic": "겨울 시즌 준비 첫 회의"}, SCRIPT, spec, 5101)
