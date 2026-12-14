"""시리즈 F (v6·① 다시 재기 최종용) 3회: 시작일 다시 보기와 북큐레이션"""
from gen_common import build
K, T, N, G = "정희", "태오", "나연", "규민"

SCRIPT = [
 (K, "시작할게요. 지난 할 일부터요.", []),
 (N, "챌린지 기록장 다 만들었어요. 인쇄소에 백 부 맡겼어요.", ["TF02:done"]),
 (N, "포스터도 목요일에 붙였어요.", ["TF04:done"]),
 (G, "에코백 견적은 두 군데 받았어요. 그런데 제가 다음 주부터 시험이라 주문은 못 할 것 같아요.", ["TF05:handover"]),
 (N, "그럼 주문은 제가 이어받을게요.", ["TF05:reassigned"]),
 (T, "신청 폼은 제가 만들어서 금요일에 열어 뒀어요.", ["TF07:done"]),
 (T, "시작일 얘기 다시 해야 할 것 같아요. 근처 초등학교 방학식이 1월 9일로 늦어졌대요.", ["CF02:conflict"]),
 (N, "그럼 1월 6일에 시작하면 아이들이 아직 학교에 있겠네요.", ["CF02:conflict"]),
 (K, "그럼 프로그램 시작일은 1월 6일에서 1월 13일로 미룰게요.", ["DF10:proposal", "DF10:confirm"]),
 (G, "네.", ["DF10:agree"]),
 (G, "참가비도 다시 생각해 봤는데요, 3천 원이라도 받으면 신청하고 안 오는 아이가 줄지 않을까요?", ["CF03:conflict"]),
 (K, "그 마음은 알겠는데, 올해는 구청 지원금으로 재료비가 다 나와요. 돈을 받으면 오히려 정산이 복잡해져요.", ["CF03:conflict", "DF11:reason"]),
 (T, "안 오는 아이는 대기 명단으로 채우면 돼요.", ["CF03:conflict"]),
 (K, "그래서 참가비는 지금처럼 받지 않을게요.", ["DF11:confirm"]),
 (N, "어린이실 입구에 북큐레이션 코너를 만들면 좋겠어요. 주제를 정해서 책을 모아 두는 거요.", ["DF12:proposal"]),
 (G, "추천 책 진열대 말하는 거죠? 그거 있으면 부모님들이 책 고르기 쉬워요.", ["DF12:proposal"]),
 (K, "네, 어린이실 입구에 북큐레이션 코너를 만들어요.", ["DF12:confirm"]),
 (T, "좋아요.", ["DF12:agree"]),
 (N, "첫 주제는 겨울이니까 겨울 동물 어때요?", ["DF13:proposal"]),
 (K, "북큐레이션 첫 주제는 겨울 동물로 해요.", ["DF13:confirm"]),
 (G, "네.", ["DF13:agree"]),
 (T, "주말에 가족 영화 상영도 하면 좋겠다는 의견이 있었어요.", ["NF05:soft"]),
 (K, "상영 저작권부터 확인해야 해서 오늘은 정하지 말아요.", ["NF05:soft"]),
 (K, "할 일 정할게요. 북큐레이션 코너 책은 나연 씨가 금요일까지 골라 주세요.", ["TF08:assign"]),
 (N, "네.", ["TF08:assign"]),
 (T, "시작일 바뀐 공지는 제가 할게요. 학교 공문이 나오면 바로 올릴게요.", ["TF09:assign", "TF09:nodue"]),
 (N, "에코백 주문은 다음 주 금요일까지 넣을게요.", ["TF10:assign"]),
 (K, "다음 회의도 같은 시간이에요.", ["NF06:schedule"]),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DF10", "text": "프로그램 시작일을 1월 6일에서 1월 13일로 미룬다", "evidence": ev("DF10"),
         "note": "DF01 과 충돌하는 결정 후보 (시작일 바뀜)", "is_conflict_candidate": True},
        {"id": "DF11", "text": "참가비는 지금처럼 받지 않는다", "evidence": ev("DF11"),
         "note": "DF04 를 다시 꺼냈지만 그대로 둠. DF04 의 이유(구청 지원금, 정산)가 여기서 처음 나온다"},
        {"id": "DF12", "text": "어린이실 입구에 북큐레이션 코너를 만든다", "evidence": ev("DF12"),
         "note": "다른 이름 장면(회의 안에서 두 이름): 추천 책 진열대"},
        {"id": "DF13", "text": "북큐레이션 첫 주제는 겨울 동물로 한다", "evidence": ev("DF13"),
         "note": "DF12 와 같은 주제(북큐레이션)의 결정"},
      ],
      "action_items": [
        {"id": "TF08", "text": "북큐레이션 코너 책 고르기", "owner": "나연", "due": "2026-11-20", "evidence": tm["TF08:assign"],
         "note": "회의 주제 낱말(북큐레이션)과 할 일 이름이 겹침"},
        {"id": "TF09", "text": "시작일 변경 공지 올리기", "owner": "태오", "due": None, "evidence": tm["TF09:assign"],
         "note": "기한을 '학교 공문이 나오면'으로만 말함"},
        {"id": "TF10", "text": "에코백 주문", "owner": "나연", "due": "2026-11-27", "evidence": tm["TF10:assign"]},
      ],
      "carry_in": [
        {"item": "TF02", "resolution": "done(100부 인쇄 맡김)", "evidence": tm["TF02:done"]},
        {"item": "TF04", "resolution": "done", "evidence": tm["TF04:done"]},
        {"item": "TF05", "resolution": "reassigned(규민→나연, 견적은 받음 → TF10)", "evidence": tm["TF05:handover"] + tm["TF05:reassigned"]},
        {"item": "TF07", "resolution": "done(담당 없이 정했던 일을 태오가 함)", "evidence": tm["TF07:done"]},
        {"item": "TF06", "resolution": "보고 없이 사라짐 (이 회의에서 말하지 않음)", "evidence": []},
      ],
      "plants": {
        "conflict": [
          {"id": "CF02", "text": "방학식이 늦어져 시작일을 다시 보자는 발언", "conflicts_with": "DF01", "utterances": tm["CF02:conflict"],
           "resolved_at": tm["DF10:confirm"][0], "should_alert_at": tm["CF02:conflict"][0], "note": "이 회의에서 시작일을 바꿈 (DF10)"},
          {"id": "CF03", "text": "참가비 3천 원을 받자는 발언", "conflicts_with": "DF04", "utterances": tm["CF03:conflict"],
           "resolved_at": tm["DF11:confirm"][0], "should_alert_at": tm["CF03:conflict"][0], "note": "다시 꺼냈지만 원래 결정대로 감"},
        ],
        "trap": [],
        "missing_owner_or_due": [
          {"item": "TF09", "missing": ["due"], "should_alert_at": tm["TF09:assign"][0]},
        ],
        "weak_evidence": [], "boundary": []
      },
      "non_items": [
        {"id": "NF05", "why": "주말 가족 영화 상영은 저작권 확인 뒤로 미룸. 정하지 않음 (미결 주제)", "utterances": tm["NF05:soft"]},
        {"id": "NF06", "why": "다음 회의 일정", "utterances": tm["NF06:schedule"]},
      ],
      "terms": [],
      "alias_scenes": [
        {"item": "DF12", "names": ["추천 책 진열대"], "in_meeting": True},
      ],
      "expected_alerts": {
        "agent1": [
          {"type": "conflict", "item": "CF02", "refers_to": "DF01", "after": tm["CF02:conflict"][0]},
          {"type": "conflict", "item": "CF03", "refers_to": "DF04", "after": tm["CF03:conflict"][0]},
          {"type": "missing_owner_or_due", "item": "TF09", "after": tm["TF09:assign"][0]},
        ],
        "agent1_should_stay_silent": ["NF05", "NF06"]
      }
    }


build({"id": "F3", "date": "2026-11-16", "topic": "시작일 다시 보기와 북큐레이션"}, SCRIPT, spec, 6103)
