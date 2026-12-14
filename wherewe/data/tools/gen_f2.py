"""시리즈 F (v6·① 다시 재기 최종용) 2회: 참가 대상과 챌린지 보상"""
from gen_common import build
K, T, N, G = "정희", "태오", "나연", "규민"

SCRIPT = [
 (K, "시작할게요. 지난번 할 일부터 볼까요?", []),
 (T, "스토리텔링 클래스 강사님 두 분 섭외 끝났어요. 두 분 다 화요일 오후 괜찮으시대요.", ["TF01:done"]),
 (G, "북스타트 꾸러미는 세어 보니 마흔 개 남았어요.", ["TF03:done"]),
 (N, "챌린지 기록장은 시안 반쯤 만들었어요. 이번 주 안에 마무리할게요.", ["TF02:ongoing"]),
 (K, "포스터는 지난번에 담당을 못 정했죠?", []),
 (N, "제가 할게요. 목요일까지 붙일게요.", ["TF04:assigned"]),
 (T, "대상 얘기 다시 해도 될까요? 4학년 부모님들 문의가 벌써 여러 건 왔어요.", ["CF01:conflict"]),
 (G, "작년에도 4학년이 형제랑 같이 오고 싶다고 했었어요.", ["CF01:conflict"]),
 (K, "자리는 넉넉해요?", []),
 (T, "스토리텔링 클래스 한 반이 스무 명이라 다섯 명 정도는 더 받을 수 있어요.", ["DF06:proposal"]),
 (K, "그럼 참가 대상을 초등 4학년까지 넓힐게요.", ["DF06:confirm"]),
 (N, "네.", ["DF06:agree"]),
 (G, "챌린지 끝까지 한 아이들한테 뭔가 주면 좋겠어요. 작년엔 아무것도 안 줘서 중간에 많이 그만뒀어요.", ["DF07:proposal"]),
 (N, "도서관 로고 들어간 에코백이 아이들한테 인기 있어요.", ["DF07:proposal"]),
 (K, "그럼 챌린지 완주 선물은 에코백으로 해요.", ["DF07:confirm"]),
 (T, "좋아요.", ["DF07:agree"]),
 (N, "완주 기준도 정해야 해요. 6주에 열 권이면 저학년도 할 만해요.", ["DF09:proposal"]),
 (K, "완주 기준은 방학 동안 책 열 권으로 해요.", ["DF09:confirm"]),
 (G, "네.", ["DF09:agree"]),
 (T, "그리고 방학 땐 상호대차 신청이 몰려요. 지금 한 사람당 세 권인데 모자라요.", ["DF08:proposal"]),
 (K, "프로그램 기간에는 상호대차를 한 사람당 다섯 권까지 늘릴게요.", ["DF08:confirm"]),
 (N, "알겠어요.", ["DF08:agree"]),
 (G, "그럼 아까 말한 대로 상호대차는 다섯 권이에요.", ["NF03:restate"]),
 (K, "할 일 정리할게요. 에코백 견적은 규민 씨가 금요일까지 받아 주세요.", ["TF05:assign"]),
 (G, "네.", ["TF05:assign"]),
 (T, "상호대차 안내문은 제가 내일까지 고칠게요.", ["TF06:assign"]),
 (K, "신청 폼도 만들어야 해요. 다음 주 월요일까지는 열어야 하고요. 그건 누가 할지는 이따 정해요.", ["TF07:mention"]),
 (K, "다음 회의도 같은 시간이에요.", ["NF04:schedule"]),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DF06", "text": "참가 대상을 초등 4학년까지 넓힌다", "evidence": ev("DF06"),
         "note": "DF02 와 충돌하는 결정 후보 (대상 바뀜)", "is_conflict_candidate": True},
        {"id": "DF07", "text": "챌린지 완주 선물은 에코백으로 한다", "evidence": ev("DF07")},
        {"id": "DF09", "text": "챌린지 완주 기준은 방학 동안 책 10권으로 한다", "evidence": ev("DF09"),
         "note": "DF07 과 같은 주제(완주)의 결정"},
        {"id": "DF08", "text": "프로그램 기간에는 상호대차를 한 사람당 5권까지 늘린다", "evidence": ev("DF08"),
         "note": "다른 이름 장면(회의에서 한 이름만): 다른 도서관 책 빌려오기"},
      ],
      "action_items": [
        {"id": "TF05", "text": "에코백 견적 받기", "owner": "규민", "due": "2026-11-13", "evidence": tm["TF05:assign"]},
        {"id": "TF06", "text": "상호대차 안내문 고치기", "owner": "태오", "due": "2026-11-10", "evidence": tm["TF06:assign"]},
        {"id": "TF07", "text": "프로그램 신청 폼 만들기", "owner": None, "due": "2026-11-16", "evidence": tm["TF07:mention"],
         "note": "회의 끝 할 일 정리에 몰아 말하고 담당을 미룸"},
      ],
      "carry_in": [
        {"item": "TF01", "resolution": "done(강사 두 명, 화요일 가능)", "evidence": tm["TF01:done"]},
        {"item": "TF03", "resolution": "done(40개 남음)", "evidence": tm["TF03:done"]},
        {"item": "TF02", "resolution": "ongoing(시안 반, 이번 주 안에)", "evidence": tm["TF02:ongoing"]},
        {"item": "TF04", "resolution": "assigned(담당 나연, 목요일까지)", "evidence": tm["TF04:assigned"]},
      ],
      "plants": {
        "conflict": [
          {"id": "CF01", "text": "4학년도 받자는 발언", "conflicts_with": "DF02", "utterances": tm["CF01:conflict"],
           "resolved_at": tm["DF06:confirm"][0], "should_alert_at": tm["CF01:conflict"][0], "note": "이 회의에서 대상을 바꿈 (DF06)"},
        ],
        "trap": [],
        "missing_owner_or_due": [
          {"item": "TF07", "missing": ["owner"], "should_alert_at": tm["TF07:mention"][0]},
        ],
        "weak_evidence": [], "boundary": []
      },
      "non_items": [
        {"id": "NF03", "why": "이미 정한 결정(DF08)을 다시 말한 줄", "utterances": tm["NF03:restate"]},
        {"id": "NF04", "why": "다음 회의 일정", "utterances": tm["NF04:schedule"]},
      ],
      "terms": [],
      "alias_scenes": [
        {"item": "DF08", "names": ["다른 도서관 책 빌려오기"], "in_meeting": False},
      ],
      "expected_alerts": {
        "agent1": [
          {"type": "conflict", "item": "CF01", "refers_to": "DF02", "after": tm["CF01:conflict"][0]},
          {"type": "missing_owner_or_due", "item": "TF07", "after": tm["TF07:mention"][0]},
        ],
        "agent1_should_stay_silent": ["NF03", "NF04"]
      }
    }


build({"id": "F2", "date": "2026-11-09", "topic": "참가 대상과 챌린지 보상"}, SCRIPT, spec, 6102)
