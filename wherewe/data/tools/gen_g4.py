"""시리즈 G 4회: 겨울 관리 중간 점검"""
from gen_common import build
S, D, Y, K = "세아", "동하", "유진", "경민"

SCRIPT = [
 (Y, "이번 주엔 눈이 두 번이나 왔어요.", []),
 (S, "올해 마지막 회의예요. 지난번 할 일부터 볼게요.", []),
 (D, "분리수거 요일 바뀐 건 방송하고 게시판에 붙였어요.", ["TG08:done"]),
 (D, "경로당 난방 타이머도 8시로 바꿨습니다.", ["TG09:done"]),
 (Y, "헬스장 안내판은 시안이 나왔고, 다음 주에 붙일 수 있을 것 같아요.", ["TG10:ongoing"]),
 (K, "주차 스티커 재발급 신청은 마흔두 집이 했어요.", ["TG07:done"]),
 (S, "생각보다 많네요.", []),
 (K, "작년보다 열 집 정도 많아요.", []),
 (D, "제설 기준 얘기를 다시 해야 할 것 같아요. 지난주 2센티 왔을 때 안 치웠는데 101동 앞에서 넘어지신 분이 있었어요.", ["CG04:conflict"]),
 (Y, "얼어붙으면 2센티도 위험해요.", ["CG04:conflict", "DG10:proposal"]),
 (S, "그럼 제설은 1센티만 쌓여도 시작해요. 시작 시각은 새벽 5시 그대로요.", ["DG10:confirm"]),
 (K, "네.", ["DG10:agree"]),
 (S, "다시 말하지만 이제 1센티부터예요.", ["NG10:restate"]),
 (Y, "연말 단지 소독도 날짜를 잡아야 해요.", ["DG11:proposal"]),
 (S, "단지 소독은 12월 29일에 해요.", ["DG11:confirm"]),
 (D, "좋습니다.", ["DG11:agree"]),
 (K, "작년엔 소독하는 날 엘리베이터 냄새 때문에 민원이 좀 있었어요.", []),
 (D, "오전에 했을 때가 민원이 적었어요.", []),
 (Y, "소독 업체에는 제가 수요일까지 날짜 확정해서 연락할게요.", ["TG11:assign"]),
 (K, "관리비 인상 얘기도 나오던데요.", ["NG11:soft"]),
 (S, "그건 내년 예산 보고 1월에 따로 얘기해요.", ["NG11:soft"]),
 (S, "할 일 정리할게요. 지하주차장에 결로 생긴 곳도 사진 찍어서 정리해 둬야 해요.", ["TG12:mention"]),
 (S, "누가 언제 할지는 다음에 정해요.", ["TG12:defer"]),
 (S, "내년 첫 회의는 1월 4일 저녁 7시예요.", ["NG12:schedule"]),
 (D, "수고하셨습니다.", []),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DG10", "text": "제설은 1cm만 쌓여도 새벽 5시에 시작한다", "evidence": ev("DG10"),
         "note": "DG01 과 충돌하는 결정 후보 (시작 기준 바뀜)", "is_conflict_candidate": True},
        {"id": "DG11", "text": "연말 단지 소독은 12월 29일에 한다", "evidence": ev("DG11")},
      ],
      "action_items": [
        {"id": "TG11", "text": "소독 업체에 날짜 확정 연락", "owner": "유진", "due": "2026-12-23", "evidence": tm["TG11:assign"]},
        {"id": "TG12", "text": "지하주차장 결로 생긴 곳 사진 찍어 정리", "owner": None, "due": None, "evidence": tm["TG12:mention"] + tm["TG12:defer"]},
      ],
      "carry_in": [
        {"item": "TG08", "resolution": "done(방송·게시)", "evidence": tm["TG08:done"]},
        {"item": "TG09", "resolution": "done(타이머 8시)", "evidence": tm["TG09:done"]},
        {"item": "TG10", "resolution": "ongoing(시안 나옴, 다음 주)", "evidence": tm["TG10:ongoing"]},
        {"item": "TG07", "resolution": "done(42가구 신청)", "evidence": tm["TG07:done"]},
      ],
      "plants": {
        "conflict": [
          {"id": "CG04", "text": "2cm 에도 넘어진 사람이 있었다는 발언", "conflicts_with": "DG01", "utterances": tm["CG04:conflict"],
           "resolved_at": tm["DG10:confirm"][0], "resolved_by": "DG10", "should_alert_at": tm["CG04:conflict"][0],
           "note": "이 회의에서 시작 기준을 바꿈 (DG10)"},
        ],
        "trap": [],
        "missing_owner_or_due": [
          {"item": "TG12", "missing": ["owner", "due"], "should_alert_at": tm["TG12:defer"][0], "note": "회의 끝 할 일 정리에 몰아 말하고 담당·기한을 미룸"},
        ],
        "weak_evidence": [], "boundary": []
      },
      "reply_owner": [],
      "non_items": [
        {"id": "NG10", "why": "이미 정한 결정(DG10)을 다시 말한 줄", "utterances": tm["NG10:restate"]},
        {"id": "NG11", "why": "관리비 인상은 1월에 따로. 정하지 않음 (미결 주제)", "utterances": tm["NG11:soft"]},
        {"id": "NG12", "why": "다음 회의 일정", "utterances": tm["NG12:schedule"]},
      ],
      "terms": [],
      "alias_scenes": [],
      "expected_alerts": {
        "agent1": [
          {"type": "conflict", "item": "CG04", "refers_to": "DG01", "after": tm["CG04:conflict"][0]},
          {"type": "missing_owner_or_due", "item": "TG12", "after": tm["TG12:defer"][0]},
        ],
        "agent1_should_stay_silent": ["NG10", "NG11", "NG12"]
      }
    }


build({"id": "G4", "date": "2026-12-21", "topic": "겨울 관리 중간 점검"}, SCRIPT, spec, 7104)
