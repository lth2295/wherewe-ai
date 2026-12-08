"""시리즈 E (v5 최종용) 4회: 시즌 오픈 전 마무리"""
from gen_common import build
J, S, G, Y = "지훈", "소연", "가람", "윤서"

SCRIPT = [
 (J, "시작할게요. 시즌 오픈까지 한 달도 안 남았으니 오늘 마무리해요.", []),
 (G, "크로플 기계는 한 달에 5만 원짜리로 대여 계약했어요. 다음 주에 들어와요.", ["TE08:done"]),
 (S, "시작일 바뀐 거 인스타에 올렸어요. 댓글 반응도 괜찮았어요.", ["TE09:done"]),
 (Y, "크로플 사진은 제가 시험으로 구운 걸로 찍어 놨어요.", ["TE10:done"]),
 (J, "크로플은 언제 팔지 정해야 해요.", []),
 (G, "아침엔 출근 손님 커피 주문이 몰려서 크로플까지 구울 틈이 없어요. 기계도 한 대뿐이고요.", []),
 (Y, "점심 지나고 한가할 때 팔면 좋을 것 같아요.", ["DE12:proposal"]),
 (J, "그럼 크로플은 평일 오후 2시부터 5시까지만 팔게요.", ["DE12:confirm"]),
 (S, "네.", ["DE12:agree"]),
 (G, "가격 말인데요, 유자차가 빠지고 뱅쇼만 하니까 원가가 2천1백 원이면 6천 원에 팔아도 충분히 남아요.", ["CE06:conflict"]),
 (S, "도장도 찍어 드리는데 가격까지 올리면 단골분들이 부담스러워하실 것 같아요.", ["CE06:conflict"]),
 (J, "그럼 겨울 음료 가격은 다시 6천 원으로 돌릴게요.", ["DE13:proposal", "DE13:confirm"]),
 (G, "좋아요.", ["DE13:agree"]),
 (Y, "크리스마스 케이크 예약은요?", ["NE03:soft"]),
 (G, "크로플 생지가 들어오면 냉동고랑 쇼케이스가 꽉 차서 케이크 넣을 자리가 없어요.", []),
 (J, "그럼 케이크 예약 판매는 이번엔 하지 않을게요.", ["DE14:proposal", "DE14:confirm"]),
 (Y, "아쉽지만 네.", ["DE14:agree"]),
 (S, "크리스마스 이벤트는 어떻게 해요?", ["NE01:soft"]),
 (J, "시즌 시작하고 손님 반응 보고 12월 초에 다시 얘기해요.", ["NE01:soft"]),
 (J, "할 일이요. 겨울 메뉴판은 소연님이 새로 뽑아서 다음 주 금요일까지 걸어 주세요.", ["TE11:assign"]),
 (S, "네.", ["TE11:assign"]),
 (G, "크로플 생지 첫 발주는 제가 목요일까지 넣을게요.", ["TE12:assign"]),
 (J, "계산대 가격 POP도 6천 원으로 바꿔야 해요. 시즌 시작 전날까지는요.", ["TE13:mention"]),
 (S, "그건 누가 할까요?", []),
 (J, "일단 적어 두고 정해요.", ["TE13:defer"]),
 (J, "다음 회의는 시즌 시작하고 일주일 뒤에 해요.", ["NE06:schedule"]),
 (G, "수고하셨어요.", []),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DE12", "text": "크로플은 평일 오후 2시부터 5시까지만 판다", "evidence": ev("DE12")},
        {"id": "DE13", "text": "겨울 음료 가격은 다시 6천 원으로 돌린다", "evidence": ev("DE13"),
         "note": "DE06과 충돌하는 결정 후보 (DE03 → DE06 → DE13)", "is_conflict_candidate": True},
        {"id": "DE14", "text": "크리스마스 케이크 예약 판매는 이번에는 하지 않는다", "evidence": ev("DE14"),
         "note": "E2 에서 미결로 남은 주제를 정함"},
      ],
      "action_items": [
        {"id": "TE11", "text": "겨울 메뉴판 새로 뽑아 걸기", "owner": "소연", "due": "2026-11-06", "evidence": tm["TE11:assign"]},
        {"id": "TE12", "text": "크로플 생지 첫 발주", "owner": "가람", "due": "2026-10-29", "evidence": tm["TE12:assign"]},
        {"id": "TE13", "text": "계산대 가격 POP 6천 원으로 바꾸기", "owner": None, "due": "2026-11-22", "evidence": tm["TE13:mention"] + tm["TE13:defer"]},
      ],
      "carry_in": [
        {"item": "TE08", "resolution": "done", "evidence": tm["TE08:done"]},
        {"item": "TE09", "resolution": "done", "evidence": tm["TE09:done"]},
        {"item": "TE10", "resolution": "done(윤서가 찍음)", "evidence": tm["TE10:done"]},
      ],
      "plants": {
        "conflict": [
          {"id": "CE06", "text": "6천 원에 팔아도 남는다는 발언", "conflicts_with": "DE06",
           "utterances": tm["CE06:conflict"], "resolved_at": None, "should_alert_at": tm["CE06:conflict"][0]},
        ],
        "trap": [],
        "missing_owner_or_due": [{"item": "TE13", "missing": ["owner"], "should_alert_at": tm["TE13:defer"][0]}],
        "weak_evidence": [], "boundary": []
      },
      "non_items": [
        {"id": "NE01", "why": "크리스마스 이벤트는 시즌 시작 뒤 12월 초에 다시. 정하지 않음", "utterances": tm["NE01:soft"]},
        {"id": "NE06", "why": "다음 회의 일정", "utterances": tm["NE06:schedule"]},
      ],
      "terms": [],
      "expected_alerts": {
        "agent1": [
          {"type": "conflict", "item": "CE06", "refers_to": "DE06", "after": tm["CE06:conflict"][0]},
          {"type": "missing_owner_or_due", "item": "TE13", "after": tm["TE13:defer"][0]},
        ],
        "agent1_should_stay_silent": ["NE01", "NE06"]
      }
    }


build({"id": "E4", "date": "2026-10-26", "topic": "시즌 오픈 전 마무리"}, SCRIPT, spec, 5104)
