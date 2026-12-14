"""시리즈 F (v6·① 다시 재기 최종용) 4회: 신청 열기 전 마무리 점검"""
from gen_common import build
K, T, N, G = "정희", "태오", "나연", "규민"

SCRIPT = [
 (K, "신청 열기 전 마지막 점검이에요. 지난 할 일부터요.", []),
 (N, "북큐레이션 코너 책은 절반쯤 골랐어요. 나머지는 이번 주에 고를게요.", ["TF08:ongoing"]),
 (T, "학교 공문이 나와서 시작일 바뀐 공지는 수요일에 올렸어요.", ["TF09:done"]),
 (N, "에코백은 주문 넣기 전에 다시 견적을 봤는데 단가가 올라서 예산을 넘어요.", ["CF05:conflict"]),
 (G, "책갈피 세트면 반값이고 아이들도 좋아해요.", ["DF14:proposal"]),
 (K, "그럼 완주 선물에서 에코백은 빼고 책갈피 세트로 바꿔요.", ["DF14:confirm", "TF10:cancel"]),
 (T, "네.", ["DF14:agree"]),
 (T, "스토리텔링 클래스 요일 말인데요, 강사님 한 분이 화요일보다 목요일이 더 편하다고 하셨어요.", ["CF04:conflict"]),
 (N, "목요일엔 어린이실에서 다른 수업이 있어서 방이 겹쳐요.", ["CF04:conflict"]),
 (K, "그건 강사님께 다시 여쭤보고 정해요.", ["CF04:open"]),
 (K, "신청은 12월 1일부터 온라인으로만 받을게요.", ["DF15:proposal", "DF15:confirm"]),
 (G, "알겠어요.", ["DF15:agree"]),
 (G, "코딩 수업은 어떻게 됐어요?", ["NF07:soft"]),
 (K, "강사를 아직 못 구해서 이번 겨울엔 어렵고, 내년 여름방학 때 다시 봐요.", ["NF07:soft"]),
 (K, "할 일 정리할게요. 책갈피 세트 주문은 태오 씨가 목요일까지 해 주세요.", ["TF11:assign"]),
 (T, "네.", ["TF11:assign"]),
 (T, "강사님께 요일 다시 여쭤보는 건 제가 할게요. 답 받는 대로 알려 드릴게요.", ["TF13:assign", "TF13:nodue"]),
 (K, "신청 페이지도 12월 1일 아침에 열어야 해요. 그건 누가 할지 정해야 하는데, 오늘은 일단 넘어가요.", ["TF12:mention"]),
 (K, "다음 회의는 신청 열고 한 주 뒤에 해요.", ["NF08:schedule"]),
 (N, "수고하셨어요.", []),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DF14", "text": "챌린지 완주 선물은 에코백 대신 책갈피 세트로 한다", "evidence": ev("DF14"),
         "note": "DF07 과 충돌하는 결정 후보 ('빼고 바꿔요' 말투)", "is_conflict_candidate": True},
        {"id": "DF15", "text": "신청은 12월 1일부터 온라인으로만 받는다", "evidence": ev("DF15"),
         "note": "이유를 말하지 않고 정한 결정"},
      ],
      "action_items": [
        {"id": "TF11", "text": "책갈피 세트 주문", "owner": "태오", "due": "2026-11-26", "evidence": tm["TF11:assign"]},
        {"id": "TF13", "text": "스토리텔링 클래스 요일을 강사님께 다시 묻기", "owner": "태오", "due": None,
         "evidence": tm["TF13:assign"], "note": "기한을 '답 받는 대로'로만 말함"},
        {"id": "TF12", "text": "신청 페이지 열기", "owner": None, "due": "2026-12-01", "evidence": tm["TF12:mention"],
         "note": "회의 끝 할 일 정리에 몰아 말하고 담당을 미룸"},
      ],
      "carry_in": [
        {"item": "TF08", "resolution": "ongoing(절반, 이번 주에)", "evidence": tm["TF08:ongoing"]},
        {"item": "TF09", "resolution": "done", "evidence": tm["TF09:done"]},
        {"item": "TF10", "resolution": "cancelled(에코백 대신 책갈피 → DF14)", "evidence": tm["TF10:cancel"]},
      ],
      "plants": {
        "conflict": [
          {"id": "CF05", "text": "에코백 단가가 올라 예산을 넘는다는 발언", "conflicts_with": "DF07", "utterances": tm["CF05:conflict"],
           "resolved_at": tm["DF14:confirm"][0], "should_alert_at": tm["CF05:conflict"][0], "note": "이 회의에서 완주 선물을 바꿈 (DF14)"},
          {"id": "CF04", "text": "스토리텔링 클래스를 목요일로 하자는 발언", "conflicts_with": "DF03", "utterances": tm["CF04:conflict"],
           "resolved_at": None, "should_alert_at": tm["CF04:conflict"][0], "note": "풀리지 않고 끝남"},
        ],
        "trap": [],
        "missing_owner_or_due": [
          {"item": "TF13", "missing": ["due"], "should_alert_at": tm["TF13:assign"][0]},
          {"item": "TF12", "missing": ["owner"], "should_alert_at": tm["TF12:mention"][0]},
        ],
        "weak_evidence": [], "boundary": []
      },
      "non_items": [
        {"id": "NF07", "why": "코딩 수업은 내년 여름에 다시 봄. 정하지 않음 (F1 미결 주제가 이어짐)", "utterances": tm["NF07:soft"]},
        {"id": "NF08", "why": "다음 회의 일정", "utterances": tm["NF08:schedule"]},
      ],
      "terms": [],
      "alias_scenes": [],
      "expected_alerts": {
        "agent1": [
          {"type": "conflict", "item": "CF05", "refers_to": "DF07", "after": tm["CF05:conflict"][0]},
          {"type": "conflict", "item": "CF04", "refers_to": "DF03", "after": tm["CF04:conflict"][0]},
          {"type": "missing_owner_or_due", "item": "TF13", "after": tm["TF13:assign"][0]},
          {"type": "missing_owner_or_due", "item": "TF12", "after": tm["TF12:mention"][0]},
        ],
        "agent1_should_stay_silent": ["NF07", "NF08"]
      }
    }


build({"id": "F4", "date": "2026-11-23", "topic": "신청 열기 전 마무리 점검"}, SCRIPT, spec, 6104)
