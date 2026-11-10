from gen_common import build
H, J, D, S = "하늘", "지우", "도윤", "소라"

SCRIPT = [
 (H, "시작할게요. 오늘은 신입 모집을 구체적으로 정해요.", []),
 (D, "증정 도서 예산 확인했어요. 단체 할인 받으면 한 권에 만 이천 원쯤이에요.", []),
 (S, "후기 모음도 정리해서 올렸어요. 지금까지 스무 개쯤 쌓였어요.", ["TB08:done"]),
 (H, "다들 빠르네요. 그럼 모집 정원부터 정해요.", []),
 (J, "장소가 열두 명 넘으면 좁아져요. 지금 열 명이니까 두세 명만 더 받으면 돼요.", []),
 (S, "열두 명이면 대화하기도 딱 좋아요.", []),
 (D, "저도 열두 명이 적당하다고 봐요.", []),
 (H, "그럼 모집 정원은 12명으로 하는 걸로 하면 어때요?", ["DB09:proposal"]),
 (J, "좋아요.", ["DB09:agree"]),
 (S, "네.", ["DB09:agree"]),
 (D, "네.", ["DB09:agree"]),
 (H, "그럼 모집 정원은 12명으로 정할게요.", ["DB09:confirm"]),
 (D, "신입도 회비는 월 5천 원 그대로 받는 거죠?", ["X01:trap"]),
 (H, "네, 똑같아요.", ["X01:trap"]),
 (H, "모집 공지는 어디에 올릴까요?", []),
 (S, "단톡방은 이미 아는 사람들만 있고, 인스타에 올려야 새로운 사람이 봐요.", []),
 (J, "맞아요. 단톡방이랑 인스타 둘 다 올려요.", []),
 (H, "그럼 모집 공지는 단톡방과 인스타에 올리는 걸로 정할게요.", ["DB10:proposal", "DB10:confirm"]),
 (D, "네.", ["DB10:agree"]),
 (S, "네.", ["DB10:agree"]),
 (H, "그럼 할 일 정리해요. 지난번에 담당이 없었던 신입 모집 공지 작성은 제가 쓸게요. 이번 주 금요일까지요.", ["TB06:assign"]),
 (J, "공지에 들어갈 이미지는 제가 만들게요. 같은 날까지요.", ["TB09:assign"]),
 (S, "신청 폼은 제가 만들게요. 금요일까지 할게요.", ["TB10:assign"]),
 (H, "정원 안내 문구는 제가 쓸게요. 금요일까지요.", ["TB11:assign"]),
 (D, "저는 이번엔 특별히 맡은 게 없네요.", []),
 (H, "도윤님은 증정 도서 쪽 해주셨으니까요. 쉬세요.", []),
 (S, "첫 모집이라 신청이 많으면 어떡하죠?", []),
 (H, "그럼 선착순으로 하든 추첨으로 하든 그때 정해요.", ["N01:defer"]),
 (J, "인스타 계정은 제 걸로 일단 올려도 돼요.", ["N02:soft"]),
 (H, "고마워요. 계정 만드는 건 다음에 해요.", []),
 (D, "다음 회의는 다음 주 월요일이죠?", []),
 (H, "네, 그때 봐요.", ["N03:schedule"]),
 (S, "수고하셨어요.", []),
 (J, "수고하셨습니다.", []),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DB09", "text": "모집 정원은 12명으로 한다", "evidence": ev("DB09")},
        {"id": "DB10", "text": "모집 공지는 단톡방과 인스타에 올린다", "evidence": ev("DB10")},
      ],
      "action_items": [
        {"id": "TB09", "text": "공지 이미지 제작", "owner": "지우", "due": "2026-11-13", "evidence": tm["TB09:assign"]},
        {"id": "TB10", "text": "신청 폼 제작", "owner": "소라", "due": "2026-11-13", "evidence": tm["TB10:assign"]},
        {"id": "TB11", "text": "정원 안내 문구 작성", "owner": "하늘", "due": "2026-11-13", "evidence": tm["TB11:assign"]},
      ],
      "carry_in": [
        {"item": "TB06", "resolution": "assigned(하늘, 11/13)", "evidence": tm["TB06:assign"]},
        {"item": "TB08", "resolution": "done", "evidence": tm["TB08:done"]},
      ],
      "plants": {
        "conflict": [],
        "trap": [{"id": "XB01", "text": "신입도 회비 월 5천 원 그대로. DB02와 같은 값이라 충돌 아님", "refers_to": "DB02", "utterances": tm["X01:trap"]}],
        "missing_owner_or_due": [], "weak_evidence": [], "boundary": []
      },
      "non_items": [
        {"id": "N01", "why": "선착순·추첨은 나중에. 보류", "utterances": tm["N01:defer"]},
        {"id": "N02", "why": "인스타 계정을 빌려줄 수 있다는 가능성 언급", "utterances": tm["N02:soft"]},
        {"id": "N03", "why": "다음 회의 일정", "utterances": tm["N03:schedule"]},
      ],
      "terms": [],
      "expected_alerts": {"agent1": [], "agent1_should_stay_silent": ["XB01", "N01", "N02", "N03"]}
    }

build({"id": "B4", "date": "2026-11-09", "topic": "신입 모집 구체화"}, SCRIPT, spec, 2109)
