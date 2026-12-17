"""시리즈 H 2회: 참가비와 경고 규칙"""
from gen_common import build
I, B, C, R = "이안", "보람", "찬우", "하율"

SCRIPT = [
 (B, "날이 많이 추워졌네요.", []),
 (I, "시작할게요. 지난번 할 일부터 볼까요?", []),
 (R, "구장 대관 계약은 금요일에 마쳤어요. 토요일 오후 네 시간으로요.", ["TH01:done"]),
 (B, "모집 글은 카페에 올렸고 벌써 일곱 팀이 신청했어요.", ["TH03:done"]),
 (C, "대진표는 초안까지 만들었어요. 참가팀이 확정되면 마무리할게요.", ["TH02:ongoing"]),
 (I, "공은 지난번에 맡을 사람을 못 정했죠?", []),
 (C, "제가 살게요. 20일까지 사 둘게요.", ["TH04:assigned"]),
 (B, "그런데 신청한 팀들이 15만 원은 부담된다는 말을 많이 해요.", ["CH01:conflict"]),
 (R, "대관비가 생각보다 싸게 나와서 조금 낮춰도 돼요.", ["CH01:conflict", "DH05:proposal"]),
 (I, "그럼 참가비는 팀당 12만 원으로 내릴게요.", ["DH05:confirm"]),
 (C, "좋아요.", ["DH05:agree"]),
 (C, "경고 규칙도 정해야 해요. 작년에 거친 플레이가 많았어요.", ["DH06:proposal"]),
 (I, "한 리그에서 옐로카드를 두 장 받으면 다음 경기는 못 뛰는 걸로 해요.", ["DH06:confirm"]),
 (R, "네, 그렇게 해요.", ["DH06:agree"]),
 (B, "그럼 참가비는 12만 원 맞죠?", ["NH04:restate"]),
 (I, "네, 12만 원이에요.", ["NH04:restate"]),
 (I, "바뀐 참가비를 신청한 팀들한테 알려야 해요.", ["TH05:ask"]),
 (R, "네, 그건 제가 연락 돌릴게요.", ["TH05:reply"]),
 (C, "경고 규칙은 제가 수요일까지 단톡방에 올릴게요.", ["TH07:assign"]),
 (R, "팀 조끼를 새로 맞추자는 말도 있던데요.", ["NH06:soft"]),
 (I, "조끼는 오늘 결론 안 내고 넘어갈게요. 리그 끝나고 생각해 봐요.", ["NH06:soft"]),
 (B, "회비 장부는 제가 늘 투명하게 하도록 애쓸게요.", ["NH05:attitude"]),
 (I, "그리고 각 팀 주장 연락처를 1월 15일부터 모아야 해요.", ["TH06:mention"]),
 (C, "그건 누가 모아요?", []),
 (I, "아직 맡을 사람이 없네요. 담당자는 비워 두고 정해지면 채울게요.", ["TH06:defer"]),
 (I, "다음 모임도 월요일 저녁 8시예요.", ["NH07:schedule"]),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DH05", "text": "참가비를 팀당 12만 원으로 내린다", "evidence": ev("DH05"),
         "note": "DH03 과 충돌하는 결정 후보 (참가비 바뀜)", "is_conflict_candidate": True},
        {"id": "DH06", "text": "한 리그에서 옐로카드 두 장을 받으면 다음 경기 출전 정지", "evidence": ev("DH06")},
      ],
      "action_items": [
        {"id": "TH05", "text": "바뀐 참가비를 신청 팀들에 알리기", "owner": "하율", "due": None, "evidence": tm["TH05:ask"] + tm["TH05:reply"],
         "note": "이름 없이 요청하고 하율이 '네, 그건 제가 연락 돌릴게요'로 받음"},
        {"id": "TH06", "text": "각 팀 주장 연락처 모으기", "owner": None, "due": None, "evidence": tm["TH06:mention"] + tm["TH06:defer"],
         "note": "'1월 15일부터'는 시작일이라 기한이 아니다 (#80 '부터'). 담당은 미룸"},
        {"id": "TH07", "text": "경고 규칙 단톡방에 올리기", "owner": "찬우", "due": "2027-01-13", "evidence": tm["TH07:assign"]},
      ],
      "carry_in": [
        {"item": "TH01", "resolution": "done(대관 계약 마침)", "evidence": tm["TH01:done"]},
        {"item": "TH03", "resolution": "done(모집 글 올림, 일곱 팀 신청)", "evidence": tm["TH03:done"]},
        {"item": "TH02", "resolution": "ongoing(초안까지, 참가팀 확정 뒤 마무리)", "evidence": tm["TH02:ongoing"]},
        {"item": "TH04", "resolution": "assigned(담당 찬우, 20일까지)", "evidence": tm["TH04:assigned"]},
      ],
      "plants": {
        "conflict": [
          {"id": "CH01", "text": "15만 원 참가비가 부담된다는 발언", "conflicts_with": "DH03", "utterances": tm["CH01:conflict"],
           "resolved_at": tm["DH05:confirm"][0], "resolved_by": "DH05", "should_alert_at": tm["CH01:conflict"][0],
           "note": "이 회의에서 참가비를 내림 (DH05)"},
        ],
        "trap": [],
        "missing_owner_or_due": [
          {"item": "TH05", "missing": ["due"], "should_alert_at": tm["TH05:reply"][0], "note": "답한 사람이 담당. 담당 없음으로 알리면 틀림"},
          {"item": "TH06", "missing": ["owner", "due"], "should_alert_at": tm["TH06:defer"][0], "owner_deferred": True, "start_only": True,
           "note": "시작일만 '~부터'로 말하고 담당을 미룸 ('담당자는 비워 두고 정해지면 채울게요')"},
        ],
        "weak_evidence": [], "boundary": []
      },
      "reply_owner": [{"item": "TH05", "owner": "하율", "utterances": tm["TH05:ask"] + tm["TH05:reply"]}],
      "non_items": [
        {"id": "NH04", "why": "이미 정한 결정(DH05)을 다시 말한 줄", "utterances": tm["NH04:restate"]},
        {"id": "NH05", "why": "'늘 투명하게 하도록 애쓸게요' 다짐. 구체적인 일이 아니다", "utterances": tm["NH05:attitude"], "attitude": True},
        {"id": "NH06", "why": "팀 조끼는 리그 끝나고 생각해 보기로 함. 정하지 않음 (미룬 주제)", "utterances": tm["NH06:soft"], "deferred_topic": True},
        {"id": "NH07", "why": "다음 모임 일정", "utterances": tm["NH07:schedule"]},
      ],
      "terms": [],
      "alias_scenes": [],
      "expected_alerts": {
        "agent1": [
          {"type": "conflict", "item": "CH01", "refers_to": "DH03", "after": tm["CH01:conflict"][0]},
          {"type": "missing_owner_or_due", "item": "TH05", "after": tm["TH05:reply"][0]},
          {"type": "missing_owner_or_due", "item": "TH06", "after": tm["TH06:defer"][0]},
        ],
        "agent1_should_stay_silent": ["NH04", "NH05", "NH06", "NH07"]
      }
    }


build({"id": "H2", "date": "2027-01-11", "topic": "참가비와 경고 규칙"}, SCRIPT, spec, 8102)
