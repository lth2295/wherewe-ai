"""시리즈 F (v6·① 다시 재기 최종용): 작은 공공도서관의 겨울방학 어린이 프로그램 준비 회의.
v6 규칙과 기준을 고정한 뒤에 만들었다 (docs/SERIES_F_EVAL.md). LLM 초안 → 저장소 주인 검토·확정."""
from gen_common import build
K, T, N, G = "정희", "태오", "나연", "규민"

SCRIPT = [
 (K, "다들 모였죠? 오늘은 겨울방학 어린이 프로그램 큰 틀을 잡을게요.", []),
 (T, "작년엔 방학 시작하고 2주 지나서 열었더니 신청이 적었어요.", []),
 (K, "그래서 이번엔 일찍 시작하려고요. 프로그램은 1월 6일에 시작할게요.", ["DF01:proposal", "DF01:confirm"]),
 (N, "네, 좋아요.", ["DF01:agree"]),
 (K, "대상은 어떻게 할까요?", []),
 (N, "작년에 제일 많이 온 게 저학년이었어요. 초등 1학년부터 3학년까지로 하면 될 것 같아요.", ["DF02:proposal"]),
 (K, "그럼 참가 대상은 초등 1~3학년으로 해요.", ["DF02:confirm"]),
 (G, "네.", ["DF02:agree"]),
 (T, "스토리텔링 클래스는 이번에도 하죠? 강사님이 동화를 들려주고 아이들이 이어서 이야기 만드는 거요.", ["DF03:proposal"]),
 (G, "아, 책 읽어 주는 시간 말하는 거죠? 그거 아이들이 제일 좋아했어요.", ["DF03:proposal"]),
 (K, "네, 스토리텔링 클래스는 매주 화요일 오후 2시에 열어요.", ["DF03:confirm"]),
 (N, "좋아요.", ["DF03:agree"]),
 (K, "참가비는 받지 않을게요.", ["DF04:proposal", "DF04:confirm"]),
 (T, "알겠어요.", ["DF04:agree"]),
 (N, "방학 동안 책을 많이 읽게 하는 것도 하면 좋겠어요. 몇 권 읽었는지 기록하게 하고요.", ["DF05:proposal"]),
 (G, "겨울 독서 마라톤 같은 거요? 다른 도서관에서 그렇게 부르던데요.", ["DF05:proposal"]),
 (K, "마라톤이라고 하면 구청 걷기 마라톤 행사랑 헷갈려요. 공식 이름은 윈터 리딩 챌린지로 하고, 방학 6주 동안 해요.", ["DF05:confirm", "XF01:trap"]),
 (T, "네, 챌린지로 해요.", ["DF05:agree"]),
 (G, "방학 특강으로 코딩 수업도 하면 아이들이 좋아할 것 같아요.", ["NF01:soft"]),
 (T, "강사 구하기가 어렵고 노트북도 모자라요.", ["NF01:soft"]),
 (K, "그건 좀 더 알아보고 다음에 다시 얘기해요.", ["NF01:soft"]),
 (K, "할 일 정할게요. 스토리텔링 클래스 강사 섭외는 태오 씨가 금요일까지 해 주세요.", ["TF01:assign"]),
 (T, "네, 작년 강사님께 먼저 연락해 볼게요.", ["TF01:assign"]),
 (N, "챌린지 기록장은 제가 만들게요.", ["TF02:assign"]),
 (K, "언제까지 될까요?", []),
 (N, "몇 쪽으로 할지부터 정해야 해서 날짜는 아직 모르겠어요.", ["TF02:nodue"]),
 (G, "북스타트 꾸러미가 몇 개 남았는지는 제가 목요일까지 세어 볼게요.", ["TF03:assign"]),
 (K, "고마워요. 홍보 포스터도 만들어야 해요. 다음 주 금요일까지는 붙어야 하고요.", ["TF04:mention"]),
 (N, "그건 누가 하죠?", []),
 (K, "일단 적어 두고 담당은 다음 회의에서 정해요.", ["TF04:defer"]),
 (K, "다음 회의도 월요일 오전 10시예요.", ["NF02:schedule"]),
 (T, "수고하셨어요.", []),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DF01", "text": "겨울방학 프로그램은 1월 6일에 시작한다", "evidence": ev("DF01")},
        {"id": "DF02", "text": "참가 대상은 초등 1~3학년으로 한다", "evidence": ev("DF02")},
        {"id": "DF03", "text": "스토리텔링 클래스는 매주 화요일 오후 2시에 연다", "evidence": ev("DF03"),
         "note": "다른 이름 장면(회의 안에서 두 이름): 책 읽어 주는 시간"},
        {"id": "DF04", "text": "프로그램 참가비는 받지 않는다", "evidence": ev("DF04"),
         "note": "이유를 말하지 않고 정한 결정. 이유(구청 지원금)는 F3 에서 다시 꺼낼 때 나온다"},
        {"id": "DF05", "text": "윈터 리딩 챌린지는 방학 6주 동안 한다", "evidence": ev("DF05"),
         "note": "DF01 과 같은 주제(일정)의 결정. 다른 이름 장면(회의 안에서 두 이름): 겨울 독서 마라톤"},
      ],
      "action_items": [
        {"id": "TF01", "text": "스토리텔링 클래스 강사 섭외", "owner": "태오", "due": "2026-11-06", "evidence": tm["TF01:assign"]},
        {"id": "TF02", "text": "윈터 리딩 챌린지 기록장 만들기", "owner": "나연", "due": None, "evidence": tm["TF02:assign"] + tm["TF02:nodue"]},
        {"id": "TF03", "text": "북스타트 꾸러미 남은 수량 세기", "owner": "규민", "due": "2026-11-05", "evidence": tm["TF03:assign"],
         "note": "다른 이름 장면(회의에서 한 이름만): 아기 책 선물 꾸러미"},
        {"id": "TF04", "text": "홍보 포스터 만들기", "owner": None, "due": "2026-11-13", "evidence": tm["TF04:mention"] + tm["TF04:defer"]},
      ],
      "carry_in": [],
      "plants": {
        "conflict": [],
        "trap": [{"id": "XF01", "text": "구청 걷기 마라톤 행사 (윈터 리딩 챌린지와 다른 대상)", "utterances": tm["XF01:trap"],
                  "note": "다른 이름 함정: '마라톤'은 챌린지의 다른 이름이기도 하고 다른 행사 이름이기도 하다"}],
        "missing_owner_or_due": [
          {"item": "TF02", "missing": ["due"], "should_alert_at": tm["TF02:nodue"][0], "note": "'언제까지 될까요?' 묻는 말 뒤"},
          {"item": "TF04", "missing": ["owner"], "should_alert_at": tm["TF04:defer"][0]},
        ],
        "weak_evidence": [], "boundary": []
      },
      "non_items": [
        {"id": "NF01", "why": "방학 특강 코딩 수업은 더 알아보고 정함. 정하지 않음 (미결 주제)", "utterances": tm["NF01:soft"]},
        {"id": "NF02", "why": "다음 회의 일정", "utterances": tm["NF02:schedule"]},
      ],
      "terms": [],
      "alias_scenes": [
        {"item": "DF03", "names": ["책 읽어 주는 시간"], "in_meeting": True},
        {"item": "DF05", "names": ["겨울 독서 마라톤"], "in_meeting": True},
        {"item": "TF03", "names": ["아기 책 선물 꾸러미"], "in_meeting": False},
      ],
      "expected_alerts": {
        "agent1": [
          {"type": "missing_owner_or_due", "item": "TF02", "after": tm["TF02:nodue"][0]},
          {"type": "missing_owner_or_due", "item": "TF04", "after": tm["TF04:defer"][0]},
        ],
        "agent1_should_stay_silent": ["NF01", "NF02", "XF01"]
      }
    }


build({"id": "F1", "date": "2026-11-02", "topic": "겨울방학 어린이 프로그램 첫 기획"}, SCRIPT, spec, 6101)
