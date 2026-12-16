"""시리즈 G 3회: 분리수거 요일과 경로당 난방"""
from gen_common import build
S, D, Y, K = "세아", "동하", "유진", "경민"

SCRIPT = [
 (S, "시작할게요. 지난번 할 일부터요.", []),
 (D, "송풍기는 화요일에 점검 끝났고, 이상 없대요.", ["TG03:done"]),
 (Y, "경비실 세 곳에 제설 구역 나눈 표 전달했어요.", ["TG05:done"]),
 (S, "주차 스티커 재발급은 누가 하기로 했죠?", []),
 (K, "제가 맡을게요. 이번 주 금요일까지 신청 받을게요.", ["TG07:assigned"]),
 (Y, "분리수거 말인데요, 금요일 저녁에 내놓은 게 수거 업체가 토요일 아침에 와서 밤새 쌓여 있어요.", ["CG02:conflict"]),
 (D, "업체가 일요일 아침엔 올 수 있다고 했어요.", ["CG02:conflict", "DG07:proposal"]),
 (S, "그럼 분리수거는 화요일하고 일요일 저녁으로 바꿀게요. 시간은 6시부터 10시 그대로요.", ["DG07:confirm"]),
 (K, "네, 좋아요.", ["DG07:agree"]),
 (K, "경로당 어르신들이 저녁 드시고 8시까지 계시는데 6시에 난방이 꺼져서 춥다고 하세요.", ["CG03:conflict"]),
 (S, "그럼 경로당 난방은 밤 8시까지 틀어요.", ["DG08:proposal", "DG08:confirm"]),
 (D, "알겠습니다.", ["DG08:agree"]),
 (Y, "커뮤니티센터 헬스장도 겨울에 운영 시간을 정해야 해요. 새벽에 오시는 분이 많아요.", ["DG09:proposal"]),
 (S, "헬스장은 겨울 동안 오전 6시부터 밤 10시까지 열어요.", ["DG09:confirm"]),
 (K, "좋습니다.", ["DG09:agree"]),
 (K, "택배 보관함도 모자라서 하나 더 놓으면 좋겠어요.", ["NG07:soft"]),
 (D, "자리하고 비용을 먼저 봐야 해서 이번엔 정하기 어려워요.", ["NG07:soft"]),
 (S, "택배 보관함은 알아보고 나중에 다시 얘기해요.", ["NG07:soft"]),
 (D, "분리수거 민원은 앞으로도 꾸준히 살피겠습니다.", ["NG08:attitude"]),
 (D, "분리수거 요일 바뀐 건 제가 금요일까지 방송하고 게시판에도 붙일게요.", ["TG08:assign"]),
 (S, "경로당 난방 타이머를 8시로 바꿔 주실 분 계세요?", ["TG09:ask"]),
 (D, "네, 그건 제가 하겠습니다.", ["TG09:reply"]),
 (Y, "헬스장 운영 시간 안내판은 제가 새로 만들게요.", ["TG10:assign"]),
 (S, "언제까지 될까요?", []),
 (Y, "인쇄소 답을 받아 봐야 해서 아직 모르겠어요.", ["TG10:nodue"]),
 (S, "다음 회의는 다음 주 월요일 같은 시간이에요.", ["NG09:schedule"]),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DG07", "text": "분리수거는 매주 화·일 저녁 6시~10시로 바꾼다", "evidence": ev("DG07"),
         "note": "DG03 과 충돌하는 결정 후보 (요일 바뀜)", "is_conflict_candidate": True},
        {"id": "DG08", "text": "경로당 난방은 밤 8시까지 가동한다", "evidence": ev("DG08"),
         "note": "DG04 와 충돌하는 결정 후보 (끝나는 시각 바뀜)", "is_conflict_candidate": True},
        {"id": "DG09", "text": "커뮤니티센터 헬스장은 겨울 동안 오전 6시~밤 10시에 연다", "evidence": ev("DG09")},
      ],
      "action_items": [
        {"id": "TG08", "text": "분리수거 요일 변경 방송·게시", "owner": "동하", "due": "2026-12-18", "evidence": tm["TG08:assign"]},
        {"id": "TG09", "text": "경로당 난방 타이머를 밤 8시로 바꾸기", "owner": "동하", "due": None, "evidence": tm["TG09:ask"] + tm["TG09:reply"],
         "note": "이름 없이 요청하고 동하가 '네, 그건 제가 하겠습니다'로 받음"},
        {"id": "TG10", "text": "헬스장 운영 시간 안내판 새로 만들기", "owner": "유진", "due": None, "evidence": tm["TG10:assign"] + tm["TG10:nodue"]},
      ],
      "carry_in": [
        {"item": "TG03", "resolution": "done(점검 끝, 이상 없음)", "evidence": tm["TG03:done"]},
        {"item": "TG05", "resolution": "done(경비실 세 곳에 전달)", "evidence": tm["TG05:done"]},
        {"item": "TG07", "resolution": "assigned(담당 경민, 이번 주 금요일까지)", "evidence": tm["TG07:assigned"]},
        {"item": "TG06", "resolution": "not_mentioned", "evidence": []},
      ],
      "plants": {
        "conflict": [
          {"id": "CG02", "text": "금요일 분리수거가 토요일 아침까지 쌓인다는 발언", "conflicts_with": "DG03", "utterances": tm["CG02:conflict"],
           "resolved_at": tm["DG07:confirm"][0], "resolved_by": "DG07", "should_alert_at": tm["CG02:conflict"][0],
           "note": "이 회의에서 요일을 바꿈 (DG07)"},
          {"id": "CG03", "text": "경로당 난방이 6시에 꺼져 춥다는 발언", "conflicts_with": "DG04", "utterances": tm["CG03:conflict"],
           "resolved_at": tm["DG08:confirm"][0], "resolved_by": "DG08", "should_alert_at": tm["CG03:conflict"][0],
           "note": "이 회의에서 끝나는 시각을 바꿈 (DG08)"},
        ],
        "trap": [],
        "missing_owner_or_due": [
          {"item": "TG09", "missing": ["due"], "should_alert_at": tm["TG09:reply"][0], "note": "답한 사람이 담당. 담당 없음으로 알리면 틀림"},
          {"item": "TG10", "missing": ["due"], "should_alert_at": tm["TG10:nodue"][0], "note": "'언제까지 될까요?' 묻는 말 뒤"},
        ],
        "weak_evidence": [], "boundary": []
      },
      "reply_owner": [{"item": "TG09", "owner": "동하", "utterances": tm["TG09:ask"] + tm["TG09:reply"]}],
      "non_items": [
        {"id": "NG07", "why": "택배 보관함 추가는 알아보고 나중에. 정하지 않음 (미결 주제)", "utterances": tm["NG07:soft"]},
        {"id": "NG08", "why": "'앞으로도 꾸준히 살피겠습니다' 태도 표현. 할 일이 아니다", "utterances": tm["NG08:attitude"], "attitude": True},
        {"id": "NG09", "why": "다음 회의 일정", "utterances": tm["NG09:schedule"]},
      ],
      "terms": [],
      "alias_scenes": [],
      "expected_alerts": {
        "agent1": [
          {"type": "conflict", "item": "CG02", "refers_to": "DG03", "after": tm["CG02:conflict"][0]},
          {"type": "conflict", "item": "CG03", "refers_to": "DG04", "after": tm["CG03:conflict"][0]},
          {"type": "missing_owner_or_due", "item": "TG09", "after": tm["TG09:reply"][0]},
          {"type": "missing_owner_or_due", "item": "TG10", "after": tm["TG10:nodue"][0]},
        ],
        "agent1_should_stay_silent": ["NG07", "NG08", "NG09"]
      }
    }


build({"id": "G3", "date": "2026-12-14", "topic": "분리수거 요일과 경로당 난방"}, SCRIPT, spec, 7103)
