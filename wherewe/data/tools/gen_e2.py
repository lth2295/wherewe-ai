"""시리즈 E (v5 최종용) 2회: 뱅쇼 시음과 단골 적립"""
from gen_common import build
J, S, G, Y = "지훈", "소연", "가람", "윤서"

SCRIPT = [
 (J, "시작할게요. 지난주 할 일부터 볼게요.", []),
 (G, "뱅쇼 레시피 두 가지로 시험해 봤어요. 오늘 시음해 보시면 돼요.", ["TE01:done"]),
 (Y, "유자청은 거래처 두 곳에서 견적 받는 중이에요. 이번 주에 답이 와요.", ["TE02:ongoing"]),
 (S, "영업시간 안내문은 토요일에 문 앞이랑 계산대에 붙였어요.", ["TE03:done"]),
 (J, "컵홀더랑 포장재는 담당이 없었죠? 그건 제가 거래처에 넣을게요.", ["TE04:assigned"]),
 (J, "그럼 시음해 볼까요.", []),
 (S, "맛은 좋은데 와인이 들어가니까 낮에 차 끌고 오는 손님한테는 못 권하겠어요.", ["CE01:conflict"]),
 (Y, "아이 데리고 오는 손님도 많고요. 술 파는 신고를 따로 해야 하는지도 걸려요.", []),
 (G, "끓일 때 알코올을 다 날리면 돼요. 포도주스로 만든 쪽도 맛이 괜찮았어요.", ["DE05:proposal"]),
 (J, "그럼 뱅쇼는 알코올 없는 버전으로만 팔게요.", ["DE05:confirm"]),
 (Y, "좋아요.", ["DE05:agree"]),
 (G, "그런데 재료비를 계산해 보니 과일이랑 향신료가 생각보다 비싸요. 6천 원이면 남는 게 거의 없어요.", ["CE02:conflict"]),
 (S, "근처 다른 카페들도 겨울 음료는 6천5백 원 정도 받더라고요.", ["DE06:proposal", "CE02:conflict"]),
 (J, "그럼 겨울 음료 가격은 6천 원에서 6천5백 원으로 바꿀게요.", ["DE06:confirm"]),
 (G, "네.", ["DE06:agree"]),
 (J, "다음은 단골 적립이요. 길 건너 프랜차이즈가 앱 적립을 시작해서 단골이 좀 빠졌어요.", []),
 (S, "우리도 도장 카드를 하면 어때요? 열 개 모으면 한 잔 무료로요. 앱은 어르신 손님들이 어려워하세요.", ["DE07:proposal"]),
 (J, "그럼 단골 적립은 도장 열 개에 음료 한 잔 무료로 해요.", ["DE07:confirm"]),
 (G, "좋아요.", ["DE07:agree"]),
 (J, "겨울 음료 사도 도장은 똑같이 하나 찍어 드려요.", ["DE08:proposal", "DE08:confirm"]),
 (Y, "네.", ["DE08:agree"]),
 (Y, "크리스마스 케이크 예약을 받아 보면 어떨까요? 손님들이 몇 번 물어보셨어요.", ["NE03:soft"]),
 (G, "냉장 쇼케이스가 작아서 많이는 못 받을 것 같은데요.", ["NE03:soft"]),
 (J, "그것도 다음에 다시 얘기해요.", ["NE03:soft"]),
 (J, "할 일이요. 단골 적립 스탬프 카드는 윤서님이 디자인해서 다음 주 금요일까지 인쇄 맡겨 주세요.", ["TE05:assign"]),
 (Y, "네.", ["TE05:assign"]),
 (S, "메뉴판에 겨울 음료 넣는 건 제가 할게요.", ["TE06:assign"]),
 (J, "언제쯤 될까요?", []),
 (S, "가격이 또 바뀔 수도 있어서 날짜는 좀 보고요.", ["TE06:nodue"]),
 (J, "무알코올 뱅쇼 원가 계산은 가람님이 수요일까지 해 주세요.", ["TE07:assign"]),
 (G, "알겠어요.", ["TE07:assign"]),
 (J, "다음 회의도 같은 시간이에요.", ["NE04:schedule"]),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DE05", "text": "뱅쇼는 알코올 없는 버전으로만 판다", "evidence": ev("DE05")},
        {"id": "DE06", "text": "겨울 음료 가격은 6천 원에서 6천5백 원으로 바꾼다", "evidence": ev("DE06"),
         "note": "DE03과 충돌하는 결정 후보", "is_conflict_candidate": True},
        {"id": "DE07", "text": "단골 적립은 도장 열 개에 음료 한 잔 무료로 한다", "evidence": ev("DE07")},
        {"id": "DE08", "text": "겨울 음료를 사도 적립 도장을 똑같이 하나 찍어 준다", "evidence": ev("DE08"),
         "note": "DE07 과 같은 주제(적립)의 결정. 이유를 말하지 않음"},
      ],
      "action_items": [
        {"id": "TE05", "text": "단골 적립 스탬프 카드 디자인·인쇄 맡기기", "owner": "윤서", "due": "2026-10-23", "evidence": tm["TE05:assign"],
         "note": "회의 주제(단골 적립)와 이름이 겹치는 할 일"},
        {"id": "TE06", "text": "메뉴판에 겨울 음료 넣기", "owner": "소연", "due": None, "evidence": tm["TE06:assign"] + tm["TE06:nodue"]},
        {"id": "TE07", "text": "무알코올 뱅쇼 원가 계산", "owner": "가람", "due": "2026-10-14", "evidence": tm["TE07:assign"]},
      ],
      "carry_in": [
        {"item": "TE01", "resolution": "done", "evidence": tm["TE01:done"]},
        {"item": "TE02", "resolution": "ongoing(견적 받는 중)", "evidence": tm["TE02:ongoing"]},
        {"item": "TE03", "resolution": "done", "evidence": tm["TE03:done"]},
        {"item": "TE04", "resolution": "assigned(지훈)", "evidence": tm["TE04:assigned"]},
      ],
      "plants": {
        "conflict": [
          {"id": "CE01", "text": "와인이 들어간 뱅쇼를 낮 손님에게 권하기 어렵다는 발언", "conflicts_with": "DE02",
           "utterances": tm["CE01:conflict"], "resolved_at": None, "should_alert_at": tm["CE01:conflict"][0],
           "note": "메뉴는 그대로 두고 알코올만 뺌 (DE05)"},
          {"id": "CE02", "text": "6천 원이면 남는 게 없다는 발언", "conflicts_with": "DE03",
           "utterances": tm["CE02:conflict"], "resolved_at": None, "should_alert_at": tm["CE02:conflict"][0]},
        ],
        "trap": [],
        "missing_owner_or_due": [{"item": "TE06", "missing": ["due"], "should_alert_at": tm["TE06:nodue"][0]}],
        "weak_evidence": [], "boundary": []
      },
      "non_items": [
        {"id": "NE03", "why": "크리스마스 케이크 예약은 다음에 다시. 정하지 않음", "utterances": tm["NE03:soft"]},
        {"id": "NE04", "why": "다음 회의 일정", "utterances": tm["NE04:schedule"]},
      ],
      "terms": [],
      "expected_alerts": {
        "agent1": [
          {"type": "conflict", "item": "CE02", "refers_to": "DE03", "after": tm["CE02:conflict"][0]},
          {"type": "missing_owner_or_due", "item": "TE06", "after": tm["TE06:nodue"][0]},
        ],
        "agent1_should_stay_silent": ["NE03", "NE04"]
      }
    }


build({"id": "E2", "date": "2026-10-12", "topic": "뱅쇼 시음과 단골 적립"}, SCRIPT, spec, 5102)
