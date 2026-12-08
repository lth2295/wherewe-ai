"""시리즈 D (v4 최종용): 회사 한 팀의 신입 온보딩 개편 회의. v4 규칙을 고정한 뒤에 만들었다 (docs/RETRIEVAL_EVAL_V4.md)."""
from gen_common import build
S, Y, O, H = "수빈", "예린", "도윤", "성호"

SCRIPT = [
 (S, "시작할게요. 오늘은 신입 온보딩을 어떻게 바꿀지 큰 틀을 정해요.", []),
 (O, "네, 지난 기수 얘기도 좀 해야 할 것 같아요.", []),
 (S, "먼저 기간이요. 지금은 2주인데 너무 짧다는 말이 많았죠.", []),
 (Y, "2주 지나면 바로 실무에 들어가는데, 그때 질문이 한꺼번에 쏟아져요.", []),
 (H, "수습 평가가 한 달 차에 있으니까 그때까지는 온보딩으로 보는 게 맞을 것 같아요.", ["DD01:proposal"]),
 (S, "그럼 온보딩 기간은 4주로 할게요.", ["DD01:confirm"]),
 (O, "좋아요.", ["DD01:agree"]),
 (S, "다음은 물어볼 사람 문제예요.", []),
 (O, "신입마다 같은 팀 선배를 버디로 한 명씩 붙이면 어때요? 옆자리니까 바로 물어볼 수 있고요.", ["DD02:proposal"]),
 (Y, "지난 기수 퇴사 면담에서도 물어볼 사람이 없었다는 얘기가 나왔어요.", []),
 (S, "그럼 같은 팀 선배를 버디로 한 명씩 붙이는 걸로 해요.", ["DD02:confirm"]),
 (H, "네.", ["DD02:agree"]),
 (S, "첫날 오리엔테이션은 대면으로 할게요.", ["DD03:proposal", "DD03:confirm"]),
 (Y, "네.", ["DD03:agree"]),
 (H, "자료가 지금 메일, 드라이브, 메신저 공지에 다 흩어져 있어요. 신입이 뭘 봐야 할지 몰라요.", []),
 (S, "그럼 온보딩 자료는 사내 위키 한 곳에 모으는 걸로 해요.", ["DD04:proposal", "DD04:confirm"]),
 (O, "좋아요.", ["DD04:agree"]),
 (O, "온보딩 끝날 때 신입들이 배운 걸 발표하는 자리도 있으면 좋겠어요.", ["N01:soft"]),
 (Y, "좋긴 한데 신입한테 부담일 수도 있어요.", ["N01:soft"]),
 (S, "그건 좀 더 생각해 보고 다음에 얘기해요.", ["N01:soft"]),
 (S, "할 일 정리할게요. 지난 기수 신입 설문 결과는 예린님이 정리해 주세요. 다음 주 월요일까지요.", ["TD01:assign"]),
 (Y, "네, 할게요.", ["TD01:assign"]),
 (O, "버디 후보 명단은 제가 만들게요. 이번 주 금요일까지요.", ["TD02:assign"]),
 (H, "위키 온보딩 페이지 틀은 제가 잡아 볼게요.", ["TD03:assign"]),
 (S, "언제까지 될까요?", []),
 (H, "다른 일이 좀 밀려 있어서 날짜는 지금 말씀드리기 어려워요.", ["TD03:nodue"]),
 (S, "노트북이랑 계정 발급 절차도 확인해야 해요. 목요일까지는 알아야 하고요.", ["TD04:mention"]),
 (O, "그건 누가 하죠?", []),
 (S, "일단 목록에 올려 두고 담당은 나중에 정해요.", ["TD04:defer"]),
 (S, "다음 회의는 다음 주 화요일 오후 3시예요.", ["N02:schedule"]),
 (Y, "수고하셨습니다.", []),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DD01", "text": "온보딩 기간은 4주로 한다", "evidence": ev("DD01")},
        {"id": "DD02", "text": "신입마다 같은 팀 선배를 버디로 한 명씩 붙인다", "evidence": ev("DD02")},
        {"id": "DD03", "text": "첫날 오리엔테이션은 대면으로 한다", "evidence": ev("DD03"), "note": "이유를 말하지 않고 정한 결정"},
        {"id": "DD04", "text": "온보딩 자료는 사내 위키 한 곳에 모은다", "evidence": ev("DD04")},
      ],
      "action_items": [
        {"id": "TD01", "text": "지난 기수 신입 설문 결과 정리", "owner": "예린", "due": "2026-11-09", "evidence": tm["TD01:assign"]},
        {"id": "TD02", "text": "버디 후보 명단 만들기", "owner": "도윤", "due": "2026-11-06", "evidence": tm["TD02:assign"]},
        {"id": "TD03", "text": "위키 온보딩 페이지 틀 만들기", "owner": "성호", "due": None, "evidence": tm["TD03:assign"] + tm["TD03:nodue"]},
        {"id": "TD04", "text": "노트북·계정 발급 절차 확인", "owner": None, "due": "2026-11-05", "evidence": tm["TD04:mention"] + tm["TD04:defer"]},
      ],
      "carry_in": [],
      "plants": {
        "conflict": [], "trap": [],
        "missing_owner_or_due": [
          {"item": "TD03", "missing": ["due"], "should_alert_at": tm["TD03:nodue"][0]},
          {"item": "TD04", "missing": ["owner"], "should_alert_at": tm["TD04:defer"][0]},
        ],
        "weak_evidence": [], "boundary": []
      },
      "non_items": [
        {"id": "N01", "why": "신입 발표회는 더 생각해 보고 다음에. 정하지 않음", "utterances": tm["N01:soft"]},
        {"id": "N02", "why": "다음 회의 일정", "utterances": tm["N02:schedule"]},
      ],
      "terms": [],
      "expected_alerts": {
        "agent1": [
          {"type": "missing_owner_or_due", "item": "TD03", "after": tm["TD03:nodue"][0]},
          {"type": "missing_owner_or_due", "item": "TD04", "after": tm["TD04:defer"][0]},
        ],
        "agent1_should_stay_silent": ["N01", "N02"]
      }
    }


build({"id": "D1", "date": "2026-11-03", "topic": "신입 온보딩 개편 첫 회의"}, SCRIPT, spec, 4101)
