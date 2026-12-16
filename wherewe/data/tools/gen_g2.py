"""시리즈 G 2회: 제설 구역과 주말 방문 주차"""
from gen_common import build
S, D, Y, K = "세아", "동하", "유진", "경민"

SCRIPT = [
 (D, "이번 주에 첫눈 와서 다들 고생 많으셨어요.", []),
 (S, "시작할게요. 지난번 할 일부터 볼까요?", []),
 (Y, "염화칼슘 20포대 어제 들어왔어요. 지하주차장 입구 창고에 쌓아 뒀어요.", ["TG01:done"]),
 (K, "방문 주차 안내문은 엘리베이터마다 다 붙였어요.", ["TG02:done"]),
 (D, "송풍기는 업체가 다음 주 화요일에 와서 점검해 준대요.", ["TG03:ongoing"]),
 (S, "분리수거장 조명은 지난번에 담당을 못 정했죠?", []),
 (Y, "제가 할게요. 수요일까지 바꿔 놓을게요.", ["TG04:assigned"]),
 (K, "그런데 방문 주차 말인데요, 주말엔 손님이 오래 계셔서 4시간은 짧다는 말이 많아요.", ["CG01:conflict"]),
 (Y, "토요일 저녁에 가족 모임 하면 4시간 넘기기 쉬워요.", ["CG01:conflict", "DG05:proposal"]),
 (S, "그럼 주말에는 방문 주차를 하루 6시간까지 할게요. 평일은 그대로 4시간이고요.", ["DG05:confirm"]),
 (D, "네, 알겠습니다.", ["DG05:agree"]),
 (D, "제설 구역도 나눠야 해요. 작년엔 다 같이 하다 보니 동 입구가 늦었어요.", ["DG06:proposal"]),
 (S, "지상 주차장하고 단지 길은 관리사무소가 맡고, 동 출입구는 각 동 경비원이 맡아요.", ["DG06:confirm"]),
 (K, "좋아요.", ["DG06:agree"]),
 (Y, "경비원분들 제설 도구는 충분해요?", []),
 (D, "삽하고 밀대는 동마다 두 개씩 있어요.", []),
 (K, "그러니까 주말은 6시간이죠?", ["NG04:restate"]),
 (S, "네, 주말은 6시간이에요.", ["NG04:restate"]),
 (D, "제설은 저희가 끝까지 책임지고 챙기겠습니다.", ["NG05:attitude"]),
 (S, "경비실에 제설 구역 나눈 거 알려 드려야 해요.", ["TG05:ask"]),
 (Y, "네, 알겠습니다. 제가 전달할게요.", ["TG05:reply"]),
 (K, "주말 방문 주차 바뀐 건 제가 내일까지 단지 앱에 올릴게요.", ["TG06:assign"]),
 (S, "할 일 정리할게요. 주차 스티커 재발급 신청도 금요일부터 받아야 해요.", ["TG07:mention"]),
 (S, "그건 누가 할지 아직 못 정했으니 이따 얘기해요.", ["TG07:defer"]),
 (S, "다음 회의도 같은 시간이에요.", ["NG06:schedule"]),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DG05", "text": "주말에는 방문 차량 주차를 하루 6시간까지 허용한다 (평일은 4시간 그대로)", "evidence": ev("DG05"),
         "note": "DG02 와 충돌하는 결정 후보 (주말 시간 바뀜)", "is_conflict_candidate": True},
        {"id": "DG06", "text": "제설은 지상 주차장·단지 길은 관리사무소, 동 출입구는 각 동 경비원이 맡는다", "evidence": ev("DG06")},
      ],
      "action_items": [
        {"id": "TG05", "text": "경비실에 제설 구역 나눈 것 전달", "owner": "유진", "due": None, "evidence": tm["TG05:ask"] + tm["TG05:reply"],
         "note": "이름 없이 요청하고 유진이 '네, 알겠습니다. 제가 전달할게요'로 받음"},
        {"id": "TG06", "text": "주말 방문 주차 변경 단지 앱에 공지", "owner": "경민", "due": "2026-12-08", "evidence": tm["TG06:assign"]},
        {"id": "TG07", "text": "주차 스티커 재발급 신청 받기", "owner": None, "due": "2026-12-11", "evidence": tm["TG07:mention"] + tm["TG07:defer"]},
      ],
      "carry_in": [
        {"item": "TG01", "resolution": "done(20포대 도착)", "evidence": tm["TG01:done"]},
        {"item": "TG02", "resolution": "done(안내문 다 붙임)", "evidence": tm["TG02:done"]},
        {"item": "TG03", "resolution": "ongoing(업체가 다음 주 화요일 점검)", "evidence": tm["TG03:ongoing"]},
        {"item": "TG04", "resolution": "assigned(담당 유진, 수요일까지)", "evidence": tm["TG04:assigned"]},
      ],
      "plants": {
        "conflict": [
          {"id": "CG01", "text": "주말엔 방문 주차 4시간이 짧다는 발언", "conflicts_with": "DG02", "utterances": tm["CG01:conflict"],
           "resolved_at": tm["DG05:confirm"][0], "resolved_by": "DG05", "should_alert_at": tm["CG01:conflict"][0],
           "note": "이 회의에서 주말 시간을 바꿈 (DG05)"},
        ],
        "trap": [],
        "missing_owner_or_due": [
          {"item": "TG05", "missing": ["due"], "should_alert_at": tm["TG05:reply"][0], "note": "답한 사람이 담당. 담당 없음으로 알리면 틀림"},
          {"item": "TG07", "missing": ["owner"], "should_alert_at": tm["TG07:defer"][0], "note": "회의 끝 할 일 정리에 몰아 말하고 담당을 미룸"},
        ],
        "weak_evidence": [], "boundary": []
      },
      "reply_owner": [{"item": "TG05", "owner": "유진", "utterances": tm["TG05:ask"] + tm["TG05:reply"]}],
      "non_items": [
        {"id": "NG04", "why": "이미 정한 결정(DG05)을 다시 말한 줄", "utterances": tm["NG04:restate"]},
        {"id": "NG05", "why": "'끝까지 책임지고 챙기겠습니다' 태도 표현. 할 일이 아니다", "utterances": tm["NG05:attitude"], "attitude": True},
        {"id": "NG06", "why": "다음 회의 일정", "utterances": tm["NG06:schedule"]},
      ],
      "terms": [],
      "alias_scenes": [],
      "expected_alerts": {
        "agent1": [
          {"type": "conflict", "item": "CG01", "refers_to": "DG02", "after": tm["CG01:conflict"][0]},
          {"type": "missing_owner_or_due", "item": "TG05", "after": tm["TG05:reply"][0]},
          {"type": "missing_owner_or_due", "item": "TG07", "after": tm["TG07:defer"][0]},
        ],
        "agent1_should_stay_silent": ["NG04", "NG05", "NG06"]
      }
    }


build({"id": "G2", "date": "2026-12-07", "topic": "제설 구역과 주말 방문 주차"}, SCRIPT, spec, 7102)
