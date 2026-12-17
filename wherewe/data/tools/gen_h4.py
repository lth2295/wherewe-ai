"""시리즈 H 4회: 리그 첫 주 점검"""
from gen_common import build
I, B, C, R = "이안", "보람", "찬우", "하율"

SCRIPT = [
 (R, "첫 주 경기 다들 고생하셨어요.", []),
 (I, "시작할게요. 지난번 할 일부터 볼게요.", []),
 (R, "구장 계약서는 일요일 오전으로 고쳐서 받아 왔어요.", ["TH09:done"]),
 (B, "주장 연락처는 여섯 팀 다 모았어요.", ["TH06:done"]),
 (C, "심판 순서표는 절반쯤 했어요. 이번 주 안에 마무리할게요.", ["TH08:ongoing"]),
 (R, "구급상자는 제가 사서 구장 사무실에 맡겨 뒀어요.", ["TH10:done"]),
 (I, "고마워요.", []),
 (C, "첫 주에 경고가 너무 많이 나와서, 두 장이면 정지인 규칙대로 하면 다음 경기에 사람이 모자란 팀이 생겨요.", ["CH04:conflict"]),
 (B, "실내라 몸싸움 경고가 많이 나오는 것 같아요.", ["CH04:conflict", "DH10:proposal"]),
 (I, "그럼 출전 정지는 옐로카드 세 장부터로 바꿔요.", ["DH10:confirm"]),
 (R, "네, 좋아요.", ["DH10:agree"]),
 (R, "그러니까 이제 경고 세 장이죠?", ["NH11:restate"]),
 (I, "네, 세 장이에요.", ["NH11:restate"]),
 (C, "교체 횟수도 정해야 한다는 말이 있었어요.", ["DH11:proposal"]),
 (I, "교체는 횟수 제한 없이 자유롭게 해요.", ["DH11:confirm"]),
 (B, "알겠어요.", ["DH11:agree"]),
 (I, "바뀐 경고 규칙을 각 팀 주장들한테 알려야 해요.", ["TH11:ask"]),
 (B, "알겠어요, 그건 제가 할게요.", ["TH11:reply"]),
 (R, "구장 바닥 미끄러운 데는 제가 수요일까지 관리실에 얘기해 둘게요.", ["TH12:assign"]),
 (B, "봄에도 리그를 열자는 팀이 있어요.", ["NH12:soft"]),
 (I, "봄 리그는 이번 리그 다 끝나고 그때 정해요.", ["NH12:soft"]),
 (R, "구장 매너는 운영진이 항상 주의 깊게 볼게요.", ["NH13:attitude"]),
 (I, "할 일 정리하면, 2월 리그 대관도 2월 5일까지 연장 신청해야 해요.", ["TH13:mention"]),
 (C, "그건 누가 해요?", []),
 (I, "맡을 사람은 정해지는 대로 단톡방에 올릴게요.", ["TH13:defer"]),
 (I, "다음 모임은 2월 1일 저녁 8시예요.", ["NH14:schedule"]),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DH10", "text": "출전 정지는 옐로카드 세 장부터로 바꾼다", "evidence": ev("DH10"),
         "note": "DH06 과 충돌하는 결정 후보 (정지 기준 바뀜)", "is_conflict_candidate": True},
        {"id": "DH11", "text": "교체는 횟수 제한 없이 자유롭게 한다", "evidence": ev("DH11")},
      ],
      "action_items": [
        {"id": "TH11", "text": "바뀐 경고 규칙을 각 팀 주장에게 알리기", "owner": "보람", "due": None, "evidence": tm["TH11:ask"] + tm["TH11:reply"],
         "note": "이름 없이 요청하고 보람이 '알겠어요, 그건 제가 할게요'로 받음"},
        {"id": "TH12", "text": "구장 바닥 미끄러운 곳 관리실에 알리기", "owner": "하율", "due": "2027-01-27", "evidence": tm["TH12:assign"]},
        {"id": "TH13", "text": "2월 리그 대관 연장 신청", "owner": None, "due": "2027-02-05", "evidence": tm["TH13:mention"] + tm["TH13:defer"]},
      ],
      "carry_in": [
        {"item": "TH09", "resolution": "done(계약서 고쳐 받음)", "evidence": tm["TH09:done"]},
        {"item": "TH06", "resolution": "done(여섯 팀 연락처 모음)", "evidence": tm["TH06:done"]},
        {"item": "TH08", "resolution": "ongoing(절반쯤, 이번 주 안에 마무리)", "evidence": tm["TH08:ongoing"]},
        {"item": "TH10", "resolution": "done(하율이 사서 구장 사무실에 둠)", "evidence": tm["TH10:done"]},
      ],
      "plants": {
        "conflict": [
          {"id": "CH04", "text": "두 장 정지 규칙이면 사람이 모자란 팀이 생긴다는 발언", "conflicts_with": "DH06", "utterances": tm["CH04:conflict"],
           "resolved_at": tm["DH10:confirm"][0], "resolved_by": "DH10", "should_alert_at": tm["CH04:conflict"][0],
           "note": "이 회의에서 정지 기준을 바꿈 (DH10)"},
        ],
        "trap": [],
        "missing_owner_or_due": [
          {"item": "TH11", "missing": ["due"], "should_alert_at": tm["TH11:reply"][0], "note": "답한 사람이 담당. 담당 없음으로 알리면 틀림"},
          {"item": "TH13", "missing": ["owner"], "should_alert_at": tm["TH13:defer"][0], "owner_deferred": True,
           "note": "회의 끝 할 일 정리에 몰아 말하고 담당만 미룸 ('맡을 사람은 정해지는 대로 단톡방에 올릴게요')"},
        ],
        "weak_evidence": [], "boundary": []
      },
      "reply_owner": [{"item": "TH11", "owner": "보람", "utterances": tm["TH11:ask"] + tm["TH11:reply"]}],
      "non_items": [
        {"id": "NH11", "why": "이미 정한 결정(DH10)을 다시 말한 줄", "utterances": tm["NH11:restate"]},
        {"id": "NH12", "why": "봄 리그는 이번 리그 끝나고 정하기로 함. 정하지 않음 (미룬 주제)", "utterances": tm["NH12:soft"], "deferred_topic": True},
        {"id": "NH13", "why": "'항상 주의 깊게 볼게요' 다짐. 구체적인 일이 아니다", "utterances": tm["NH13:attitude"], "attitude": True},
        {"id": "NH14", "why": "다음 모임 일정", "utterances": tm["NH14:schedule"]},
      ],
      "terms": [],
      "alias_scenes": [],
      "expected_alerts": {
        "agent1": [
          {"type": "conflict", "item": "CH04", "refers_to": "DH06", "after": tm["CH04:conflict"][0]},
          {"type": "missing_owner_or_due", "item": "TH11", "after": tm["TH11:reply"][0]},
          {"type": "missing_owner_or_due", "item": "TH13", "after": tm["TH13:defer"][0]},
        ],
        "agent1_should_stay_silent": ["NH11", "NH12", "NH13", "NH14"]
      }
    }


build({"id": "H4", "date": "2027-01-25", "topic": "리그 첫 주 점검"}, SCRIPT, spec, 8104)
