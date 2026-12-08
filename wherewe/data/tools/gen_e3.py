"""시리즈 E (v5 최종용) 3회: 영업시간 다시 보기와 디저트"""
from gen_common import build
J, S, G, Y = "지훈", "소연", "가람", "윤서"

SCRIPT = [
 (J, "시작할게요. 지난 할 일부터요.", []),
 (Y, "유자청 거래처는 제가 요즘 디저트 준비 때문에 바빠서 사장님께 넘겼어요.", ["TE02:handover"]),
 (J, "네, 제가 이어받아 두 곳 다 받아 봤는데 단가가 생각보다 높아요.", ["TE02:reassigned"]),
 (Y, "스탬프 카드 시안 끝내서 인쇄소에 맡겼어요. 목요일에 나와요.", ["TE05:done"]),
 (G, "무알코올 뱅쇼 원가는 한 잔에 2천1백 원 정도 나와요.", ["TE07:done"]),
 (J, "포장재는 본사 납품 업체가 겨울 디자인 컵홀더를 그냥 보내 준다고 해서 따로 주문 안 하기로 했어요.", ["TE04:cancel"]),
 (G, "마감 얘기 좀 다시 해도 될까요? 저녁 단골분들이 9시 마감을 많이 아쉬워하세요. 다시 10시로 돌리면 어때요?", ["CE03:conflict"]),
 (J, "포스 기록을 봤는데 9시 넘어서 매출이 하루 3만 원도 안 돼요.", ["CE03:conflict"]),
 (S, "그 한 시간 때문에 마감 청소가 늦어지고 인건비도 더 나가요.", ["CE03:conflict"]),
 (J, "그래서 평일 마감은 그대로 9시로 갈게요.", ["CE03:resolve"]),
 (S, "겨울 메뉴 시작일도 다시 봐야 할 것 같아요. 길 건너 프랜차이즈가 11월 중순에 겨울 메뉴를 낸대요.", ["CE04:conflict"]),
 (G, "첫눈도 11월 말로 예보됐어요. 12월까지 기다리면 손님을 거기 뺏길 것 같아요.", ["DE09:proposal", "CE04:conflict"]),
 (J, "그럼 시작일은 12월 1일에서 11월 23일로 당길게요.", ["DE09:confirm"]),
 (S, "좋아요.", ["DE09:agree"]),
 (J, "아까 유자청 얘기요. 단가가 비싸서 6천5백 원에 팔아도 남는 게 별로 없어요.", ["CE05:conflict"]),
 (G, "뱅쇼 하나만 해도 메뉴가 너무 비어 보이진 않을 거예요.", ["CE05:conflict"]),
 (J, "그럼 유자차는 빼고 겨울 음료는 뱅쇼 하나만 할게요.", ["DE11:proposal", "DE11:confirm"]),
 (Y, "네.", ["DE11:agree"]),
 (Y, "디저트 얘기도 할게요. 지금은 음료만 사 가는 손님이 대부분이라 한 번에 쓰는 돈이 적어요.", []),
 (Y, "크로플을 넣으면 음료랑 같이 사 가실 것 같아요. 냉동 생지라 굽기만 하면 돼요.", ["DE10:proposal"]),
 (J, "그럼 디저트로 크로플을 새로 넣어요.", ["DE10:confirm"]),
 (G, "좋아요.", ["DE10:agree"]),
 (J, "할 일 정할게요. 크로플 기계 대여는 가람님이 금요일까지 알아봐 주세요.", ["TE08:assign"]),
 (G, "네.", ["TE08:assign"]),
 (S, "시즌 시작일 바뀐 거 인스타에 올리는 건 제가 목요일까지 할게요.", ["TE09:assign"]),
 (J, "크로플 메뉴 사진도 찍어야 해요. 토요일까지는 있어야 하고요.", ["TE10:mention"]),
 (S, "누가 찍을까요?", []),
 (J, "그건 기계 들어오는 거 보고 정해요.", ["TE10:defer"]),
 (J, "다음 회의는 같은 시간이에요.", ["NE05:schedule"]),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DE09", "text": "겨울 메뉴 시작일을 12월 1일에서 11월 23일로 당긴다", "evidence": ev("DE09"),
         "note": "DE01과 충돌하는 결정 후보", "is_conflict_candidate": True},
        {"id": "DE10", "text": "디저트로 크로플을 새로 넣는다", "evidence": ev("DE10")},
        {"id": "DE11", "text": "유자차는 빼고 겨울 음료는 뱅쇼 하나만 한다", "evidence": ev("DE11"),
         "note": "DE02와 충돌하는 결정 후보", "is_conflict_candidate": True},
      ],
      "action_items": [
        {"id": "TE08", "text": "크로플 기계 대여 알아보기", "owner": "가람", "due": "2026-10-23", "evidence": tm["TE08:assign"]},
        {"id": "TE09", "text": "시즌 시작일 변경 인스타 공지", "owner": "소연", "due": "2026-10-22", "evidence": tm["TE09:assign"]},
        {"id": "TE10", "text": "크로플 메뉴 사진 촬영", "owner": None, "due": "2026-10-24", "evidence": tm["TE10:mention"] + tm["TE10:defer"]},
      ],
      "carry_in": [
        {"item": "TE02", "resolution": "reassigned(윤서→지훈), 단가가 높음 → DE11", "evidence": tm["TE02:handover"] + tm["TE02:reassigned"]},
        {"item": "TE05", "resolution": "done(인쇄 맡김)", "evidence": tm["TE05:done"]},
        {"item": "TE07", "resolution": "done", "evidence": tm["TE07:done"]},
        {"item": "TE04", "resolution": "cancelled(본사 업체가 보내 줌)", "evidence": tm["TE04:cancel"]},
      ],
      "plants": {
        "conflict": [
          {"id": "CE03", "text": "평일 마감을 다시 10시로 돌리자는 발언", "conflicts_with": "DE04",
           "utterances": tm["CE03:conflict"], "resolved_at": tm["CE03:resolve"][0], "should_alert_at": tm["CE03:conflict"][0],
           "note": "다시 꺼냈지만 원래 결정대로 감. DE04 의 이유가 여기서 처음 나온다"},
          {"id": "CE04", "text": "겨울 메뉴 시작일을 당기자는 발언", "conflicts_with": "DE01",
           "utterances": tm["CE04:conflict"], "resolved_at": None, "should_alert_at": tm["CE04:conflict"][0]},
          {"id": "CE05", "text": "유자청 단가가 비싸다는 발언", "conflicts_with": "DE02",
           "utterances": tm["CE05:conflict"], "resolved_at": None, "should_alert_at": tm["CE05:conflict"][0]},
        ],
        "trap": [],
        "missing_owner_or_due": [{"item": "TE10", "missing": ["owner"], "should_alert_at": tm["TE10:defer"][0]}],
        "weak_evidence": [], "boundary": []
      },
      "non_items": [
        {"id": "NE05", "why": "다음 회의 일정", "utterances": tm["NE05:schedule"]},
      ],
      "terms": [],
      "expected_alerts": {
        "agent1": [
          {"type": "conflict", "item": "CE03", "refers_to": "DE04", "after": tm["CE03:conflict"][0]},
          {"type": "conflict", "item": "CE04", "refers_to": "DE01", "after": tm["CE04:conflict"][0]},
          {"type": "conflict", "item": "CE05", "refers_to": "DE02", "after": tm["CE05:conflict"][0]},
          {"type": "missing_owner_or_due", "item": "TE10", "after": tm["TE10:defer"][0]},
        ],
        "agent1_should_stay_silent": ["NE05"]
      }
    }


build({"id": "E3", "date": "2026-10-19", "topic": "영업시간 다시 보기와 디저트"}, SCRIPT, spec, 5103)
