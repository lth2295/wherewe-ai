"""시리즈 H 3회: 경기 요일과 심판"""
from gen_common import build
I, B, C, R = "이안", "보람", "찬우", "하율"

SCRIPT = [
 (I, "시작할게요. 지난번 할 일부터요.", []),
 (C, "대진표는 다 만들어서 단톡방에 올렸어요.", ["TH02:done"]),
 (C, "공 다섯 개도 샀어요. 창고에 넣어 뒀어요.", ["TH04:done"]),
 (R, "참가비 바뀐 건 여섯 팀 모두한테 연락했어요.", ["TH05:done"]),
 (I, "주장 연락처 모으는 건 누가 하기로 했죠?", []),
 (B, "제가 맡을게요. 이번 주 금요일까지 모아 둘게요.", ["TH06:assigned"]),
 (R, "구장에서 연락이 왔는데, 토요일 오후는 다른 단체 대관이 잡혀서 일요일 오전만 된대요.", ["CH03:conflict"]),
 (C, "일요일 오전도 다들 괜찮다고 했어요.", ["CH03:conflict", "DH08:proposal"]),
 (I, "그럼 리그 경기는 매주 일요일 오전 9시부터 오후 1시까지로 옮길게요.", ["DH08:confirm"]),
 (B, "네.", ["DH08:agree"]),
 (C, "그런데 네 시간에 여섯 팀 경기를 다 넣으려면 전후반 20분씩은 빠듯해요.", ["CH02:conflict"]),
 (R, "쉬는 시간까지 넣으면 시간이 넘쳐요.", ["CH02:conflict", "DH07:proposal"]),
 (I, "경기는 전후반 각 15분으로 줄여요.", ["DH07:confirm"]),
 (B, "좋아요.", ["DH07:agree"]),
 (B, "심판은 어떻게 해요? 따로 부르면 돈이 들어요.", ["DH09:proposal"]),
 (I, "심판은 그 시간에 경기 없는 팀에서 한 명씩 돌아가며 봐요.", ["DH09:confirm"]),
 (C, "네, 그게 낫겠어요.", ["DH09:agree"]),
 (C, "판정 불만이 안 나오게 최대한 공정하게 보겠습니다.", ["NH09:attitude"]),
 (R, "구장 시간 바뀐 건 제가 내일까지 계약서 고쳐서 받아 올게요.", ["TH09:assign"]),
 (C, "심판 순서표는 제가 만들게요.", ["TH08:assign"]),
 (I, "언제쯤 받아 볼 수 있을까요?", []),
 (C, "대진표랑 다시 맞춰 봐야 해서 날짜는 아직 모르겠어요.", ["TH08:nodue"]),
 (B, "리그 끝나고 다 같이 뒤풀이를 하자는 말이 있어요.", ["NH08:soft"]),
 (I, "뒤풀이는 좀 더 두고 보고 정해요.", ["NH08:soft"]),
 (I, "할 일 정리할게요. 구급상자를 하나 사서 이번 주 금요일까지 구장에 둬야 해요.", ["TH10:mention"]),
 (B, "그건 누가 해요?", []),
 (I, "누가 맡을지는 못 정했네요. 일단 해야 할 일로만 적어 둘게요.", ["TH10:defer"]),
 (I, "다음 모임은 다음 주 월요일 같은 시간이에요.", ["NH10:schedule"]),
 (R, "수고하셨어요.", []),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DH08", "text": "리그 경기를 매주 일요일 오전 9시~오후 1시로 옮긴다", "evidence": ev("DH08"),
         "note": "DH01 과 충돌하는 결정 후보 (요일·시간 바뀜)", "is_conflict_candidate": True},
        {"id": "DH07", "text": "경기 시간을 전후반 각 15분으로 줄인다", "evidence": ev("DH07"),
         "note": "DH04 와 충돌하는 결정 후보 (경기 시간 바뀜)", "is_conflict_candidate": True},
        {"id": "DH09", "text": "심판은 그 시간에 경기 없는 팀에서 한 명씩 돌아가며 본다", "evidence": ev("DH09")},
      ],
      "action_items": [
        {"id": "TH08", "text": "심판 순서표 만들기", "owner": "찬우", "due": None, "evidence": tm["TH08:assign"] + tm["TH08:nodue"]},
        {"id": "TH09", "text": "바뀐 구장 시간으로 계약서 고쳐 받기", "owner": "하율", "due": "2027-01-19", "evidence": tm["TH09:assign"]},
        {"id": "TH10", "text": "구급상자 사서 구장에 두기", "owner": None, "due": "2027-01-22", "evidence": tm["TH10:mention"] + tm["TH10:defer"]},
      ],
      "carry_in": [
        {"item": "TH02", "resolution": "done(대진표 단톡방에 올림)", "evidence": tm["TH02:done"]},
        {"item": "TH04", "resolution": "done(공 다섯 개 삼)", "evidence": tm["TH04:done"]},
        {"item": "TH05", "resolution": "done(여섯 팀에 연락)", "evidence": tm["TH05:done"]},
        {"item": "TH06", "resolution": "assigned(담당 보람, 이번 주 금요일까지)", "evidence": tm["TH06:assigned"]},
        {"item": "TH07", "resolution": "not_mentioned", "evidence": []},
      ],
      "plants": {
        "conflict": [
          {"id": "CH03", "text": "토요일 오후 구장이 안 돼 일요일 오전만 된다는 발언", "conflicts_with": "DH01", "utterances": tm["CH03:conflict"],
           "resolved_at": tm["DH08:confirm"][0], "resolved_by": "DH08", "should_alert_at": tm["CH03:conflict"][0],
           "note": "이 회의에서 경기 요일·시간을 옮김 (DH08)"},
          {"id": "CH02", "text": "전후반 20분씩은 빠듯하다는 발언", "conflicts_with": "DH04", "utterances": tm["CH02:conflict"],
           "resolved_at": tm["DH07:confirm"][0], "resolved_by": "DH07", "should_alert_at": tm["CH02:conflict"][0],
           "note": "이 회의에서 경기 시간을 줄임 (DH07)"},
        ],
        "trap": [],
        "missing_owner_or_due": [
          {"item": "TH08", "missing": ["due"], "should_alert_at": tm["TH08:nodue"][0], "note": "'언제쯤 받아 볼 수 있을까요?' 묻는 말 뒤"},
          {"item": "TH10", "missing": ["owner"], "should_alert_at": tm["TH10:defer"][0], "owner_deferred": True,
           "note": "회의 끝 할 일 정리에 몰아 말하고 담당만 미룸 ('누가 맡을지는 못 정했네요')"},
        ],
        "weak_evidence": [], "boundary": []
      },
      "reply_owner": [],
      "non_items": [
        {"id": "NH08", "why": "뒤풀이는 두고 보고 정하기로 함. 정하지 않음 (미룬 주제)", "utterances": tm["NH08:soft"], "deferred_topic": True},
        {"id": "NH09", "why": "'최대한 공정하게 보겠습니다' 다짐. 구체적인 일이 아니다", "utterances": tm["NH09:attitude"], "attitude": True},
        {"id": "NH10", "why": "다음 모임 일정", "utterances": tm["NH10:schedule"]},
      ],
      "terms": [],
      "alias_scenes": [],
      "expected_alerts": {
        "agent1": [
          {"type": "conflict", "item": "CH03", "refers_to": "DH01", "after": tm["CH03:conflict"][0]},
          {"type": "conflict", "item": "CH02", "refers_to": "DH04", "after": tm["CH02:conflict"][0]},
          {"type": "missing_owner_or_due", "item": "TH08", "after": tm["TH08:nodue"][0]},
          {"type": "missing_owner_or_due", "item": "TH10", "after": tm["TH10:defer"][0]},
        ],
        "agent1_should_stay_silent": ["NH08", "NH09", "NH10"]
      }
    }


build({"id": "H3", "date": "2027-01-18", "topic": "경기 요일과 심판"}, SCRIPT, spec, 8103)
