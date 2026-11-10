from gen_common import build
H, J, D, S = "하늘", "지우", "도윤", "소라"

SCRIPT = [
 (H, "시작할게요. 오늘은 신입 모집이랑 후기 보상, 그리고 모임 빈도를 얘기할게요.", []),
 (S, "후기 양식은 만들어서 올렸어요. 사진, 한 줄 감상, 별점 세 가지예요.", []),
 (J, "장소 예약은 확정했어요. 카페 사장님이 토요일 오후는 자리 비워주신대요.", []),
 (H, "다행이네요. 지난 모임은 어땠어요?", []),
 (D, "열 명 중 여덟 명 왔어요. 분위기 좋았어요.", []),
 (S, "다음 책 투표도 해야겠죠.", []),
 (H, "맞아요. 그럼 신입부터요. 지금 열 명인데 더 받을지요.", []),
 (J, "문의가 몇 번 왔어요. 근데 수시로 받으면 분위기가 흐트러져요.", []),
 (D, "한꺼번에 받아서 적응하게 하는 게 나아요.", []),
 (S, "분기마다 한 번씩이 적당해요. 한 달은 너무 잦고요.", []),
 (H, "그럼 신입 회원은 분기마다 받는 걸로 하면 어때요?", ["DB06:proposal"]),
 (J, "좋아요.", ["DB06:agree"]),
 (D, "네.", ["DB06:agree"]),
 (S, "저도요.", ["DB06:agree"]),
 (H, "그럼 신입은 분기마다 모집하는 걸로 정할게요.", ["DB06:confirm"]),
 (H, "다음은 후기 보상이에요. 후기를 잘 쓰는 분께 뭘 드리면 참여가 늘 것 같아서요.", []),
 (S, "책 한 권 증정이 제일 어울려요.", []),
 (D, "비용은 얼마나 들까요? 회비로 감당되나요?", []),
 (H, "한 달에 한 권이면 이만 원 안쪽일 거예요.", []),
 (J, "그 정도면 회비로 충분해요.", []),
 (H, "그럼 후기 우수자에게 책을 증정하는 걸로 정할게요.", ["DB07:proposal", "DB07:confirm"]),
 (S, "네.", ["DB07:agree"]),
 (J, "네.", ["DB07:agree"]),
 (D, "그런데 모임 빈도 말인데요. 격주는 너무 긴 것 같아요.", ["C03:conflict"]),
 (S, "맞아요. 책이 얇은 건 일주일이면 읽는데, 격주면 흐름이 끊겨요.", ["C03:conflict"]),
 (J, "저도 매주면 더 자주 만나서 좋을 것 같아요.", ["C03:conflict"]),
 (H, "그럼 모임을 매주 토요일로 늘리는 걸로 해볼까요?", ["C03:proposal", "C03:conflict"]),
 (D, "네, 좋아요.", ["C03:agree"]),
 (S, "저도요.", ["C03:agree"]),
 (H, "그럼 그렇게 해요. 다음 달부터 매주로 가요.", ["C03:confirm"]),
 (H, "그럼 할 일 정리해요. 신입 모집 공지를 써야 해요. 다음 주 금요일까지는 올라가야 해요.", ["TB06:mention"]),
 (J, "그 전에 내용이 먼저 정리돼야겠죠.", ["TB06:defer"]),
 (H, "네, 일단 올려두고 담당은 나중에 정해요.", ["TB06:defer"]),
 (D, "증정 도서 예산은 제가 확인해볼게요. 이번 주 토요일까지요.", ["TB07:assign"]),
 (S, "후기 모음 정리는 제가 맡을게요.", ["TB08:assign"]),
 (H, "기한은요?", []),
 (S, "음, 후기가 얼마나 쌓일지 봐서요.", ["TB08:nodue"]),
 (J, "서점이랑 단체 할인 되는지는 알아볼 수 있어요.", ["N01:soft"]),
 (D, "좋아요.", []),
 (S, "근데 회장님 SNS 계정 만들기로 하지 않았어요?", []),
 (H, "그건 아직 고민 중이에요. 나중에 얘기해요.", ["N02:defer"]),
 (H, "다음 회의는 다음 주 월요일이에요.", ["N03:schedule"]),
 (J, "네.", []),
 (D, "수고하셨어요.", []),
 (H, "수고하셨습니다.", []),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DB06", "text": "신입 회원은 분기마다 모집한다", "evidence": ev("DB06")},
        {"id": "DB07", "text": "후기 우수자에게 책을 증정한다", "evidence": ev("DB07")},
        {"id": "DB08", "text": "모임을 매주 토요일로 늘린다", "evidence": ev("C03"),
         "note": "DB01과 충돌하는 결정 후보", "is_conflict_candidate": True},
      ],
      "action_items": [
        {"id": "TB06", "text": "신입 모집 공지 작성", "owner": None, "due": "2026-11-13", "evidence": tm["TB06:mention"] + tm["TB06:defer"]},
        {"id": "TB07", "text": "증정 도서 예산 확인", "owner": "도윤", "due": "2026-11-07", "evidence": tm["TB07:assign"]},
        {"id": "TB08", "text": "후기 모음 정리", "owner": "소라", "due": None, "evidence": tm["TB08:assign"] + tm["TB08:nodue"]},
      ],
      "carry_in": [],
      "plants": {
        "conflict": [{"id": "C03", "text": "모임을 매주로 늘리자는 발언", "conflicts_with": "DB01",
                      "utterances": tm["C03:conflict"], "resolved_at": None, "should_alert_at": tm["C03:conflict"][0]}],
        "trap": [],
        "missing_owner_or_due": [
          {"item": "TB06", "missing": ["owner"], "should_alert_at": tm["TB06:defer"][-1]},
          {"item": "TB08", "missing": ["due"], "should_alert_at": tm["TB08:nodue"][0]},
        ],
        "weak_evidence": [], "boundary": []
      },
      "non_items": [
        {"id": "N01", "why": "단체 할인 가능 여부를 알아볼 수 있다는 가능성 언급", "utterances": tm["N01:soft"]},
        {"id": "N02", "why": "SNS 계정은 나중에. 보류", "utterances": tm["N02:defer"]},
        {"id": "N03", "why": "다음 회의 일정", "utterances": tm["N03:schedule"]},
      ],
      "terms": [],
      "expected_alerts": {
        "agent1": [
          {"type": "conflict", "item": "C03", "refers_to": "DB01", "after": tm["C03:conflict"][0]},
          {"type": "missing_owner_or_due", "item": "TB06", "after": tm["TB06:defer"][-1]},
          {"type": "missing_owner_or_due", "item": "TB08", "after": tm["TB08:nodue"][0]},
        ],
        "agent1_should_stay_silent": ["N01", "N02", "N03"]
      }
    }

build({"id": "B3", "date": "2026-11-02", "topic": "신입 모집과 모임 빈도"}, SCRIPT, spec, 2102)
