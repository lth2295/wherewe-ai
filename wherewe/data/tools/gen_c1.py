"""시리즈 C (v3 최종용): 동네 플리마켓 준비 모임. v3 규칙을 고정한 뒤에 만들었다 (docs/RETRIEVAL_EVAL_V3.md)."""
from gen_common import build
E, H, D, J = "은비", "현우", "다은", "재민"

SCRIPT = [
 (E, "시작할게요. 오늘은 동네 플리마켓 큰 틀을 잡아요. 날짜, 장소, 셀러 규모, 참가비요.", []),
 (H, "저는 준비됐어요.", []),
 (D, "저도요.", []),
 (E, "날짜부터요. 12월 중에 하면 좋겠는데 언제가 좋을까요?", []),
 (J, "12월 둘째 주 토요일 어때요? 김장 끝나고 연말 선물 사려는 사람이 많을 때라서요.", ["DC01:proposal"]),
 (D, "셋째 주는 다들 연말 모임이 많아서 사람이 덜 올 거예요.", []),
 (E, "그럼 12월 12일 토요일로 하는 걸로 할게요.", ["DC01:confirm"]),
 (H, "좋아요.", ["DC01:agree"]),
 (D, "네.", ["DC01:agree"]),
 (E, "장소는요?", []),
 (H, "근린공원 잔디광장이 제일 넓어요. 구청에 신청만 하면 무료고요.", ["DC02:proposal"]),
 (J, "주차가 좀 불편하긴 한데 걸어오는 동네 사람 위주니까 괜찮을 것 같아요.", []),
 (E, "그럼 장소는 근린공원 잔디광장으로 해요.", ["DC02:confirm"]),
 (D, "네, 좋아요.", ["DC02:agree"]),
 (E, "셀러는 몇 팀 받을까요?", []),
 (D, "처음이니까 너무 많으면 관리가 힘들어요. 스무 팀 정도요.", ["DC03:proposal"]),
 (E, "그럼 셀러는 20팀까지 받는 걸로 할게요.", ["DC03:confirm"]),
 (J, "네.", ["DC03:agree"]),
 (H, "참가비는 받아요?", []),
 (J, "조금이라도 받아야 신청해 놓고 안 오는 사람이 줄어요.", []),
 (D, "만 원이면 부담도 크지 않고요.", ["DC04:proposal"]),
 (E, "그럼 셀러 참가비는 팀당 만 원으로 할게요.", ["DC04:confirm"]),
 (H, "좋아요.", ["DC04:agree"]),
 (D, "혹시 푸드트럭도 부르면 어때요? 먹을 게 있어야 사람들이 오래 머물러요.", ["N01:soft"]),
 (H, "공원은 음식 파는 허가가 따로 필요할 수도 있어요.", ["N01:soft"]),
 (E, "그건 좀 더 알아보고 다음에 얘기해요.", ["N01:soft"]),
 (E, "할 일 정리할게요. 구청에 공원 사용 허가를 어떻게 받는지 물어봐야 해요.", []),
 (H, "그건 제가 할게요. 다음 주 수요일까지요.", ["TC01:assign"]),
 (D, "셀러 모집 글 초안은 제가 써 볼게요. 월요일까지요.", ["TC02:assign"]),
 (J, "작년에 옆 동네에서 했던 장터 예산 자료를 제가 구해 볼게요.", ["TC03:assign"]),
 (E, "언제까지 될까요?", []),
 (J, "아는 분 답장이 와야 해서 날짜는 장담을 못 하겠어요.", ["TC03:nodue"]),
 (E, "천막이랑 테이블 빌릴 곳도 알아봐야 하는데, 이건 다음 주 목요일까지는 알아야 해요.", ["TC04:mention"]),
 (H, "누가 하죠?", []),
 (E, "일단 올려 두고 담당은 다음에 정해요.", ["TC04:defer"]),
 (D, "단체 대화방 하나 만들까요?", []),
 (E, "네, 그건 제가 지금 만들게요.", ["N02:process"]),
 (E, "다음 회의는 다음 주 목요일 저녁 8시예요.", ["N03:schedule"]),
 (H, "수고하셨어요.", []),
 (E, "수고하셨습니다.", []),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DC01", "text": "플리마켓은 12월 12일 토요일에 연다", "evidence": ev("DC01")},
        {"id": "DC02", "text": "장소는 근린공원 잔디광장으로 한다", "evidence": ev("DC02")},
        {"id": "DC03", "text": "셀러는 20팀까지 받는다", "evidence": ev("DC03")},
        {"id": "DC04", "text": "셀러 참가비는 팀당 만 원으로 한다", "evidence": ev("DC04")},
      ],
      "action_items": [
        {"id": "TC01", "text": "구청에 공원 사용 허가 방법 문의", "owner": "현우", "due": "2026-11-11", "evidence": tm["TC01:assign"]},
        {"id": "TC02", "text": "셀러 모집 글 초안 작성", "owner": "다은", "due": "2026-11-09", "evidence": tm["TC02:assign"]},
        {"id": "TC03", "text": "작년 옆 동네 장터 예산 자료 구하기", "owner": "재민", "due": None, "evidence": tm["TC03:assign"] + tm["TC03:nodue"]},
        {"id": "TC04", "text": "천막·테이블 대여처 알아보기", "owner": None, "due": "2026-11-12", "evidence": tm["TC04:mention"] + tm["TC04:defer"]},
      ],
      "carry_in": [],
      "plants": {
        "conflict": [], "trap": [],
        "missing_owner_or_due": [
          {"item": "TC03", "missing": ["due"], "should_alert_at": tm["TC03:nodue"][0]},
          {"item": "TC04", "missing": ["owner"], "should_alert_at": tm["TC04:defer"][0]},
        ],
        "weak_evidence": [], "boundary": []
      },
      "non_items": [
        {"id": "N01", "why": "푸드트럭은 더 알아보고 다음에. 정하지 않음", "utterances": tm["N01:soft"]},
        {"id": "N02", "why": "단체 대화방 만들기. 진행 합의", "utterances": tm["N02:process"]},
        {"id": "N03", "why": "다음 회의 일정", "utterances": tm["N03:schedule"]},
      ],
      "terms": [],
      "expected_alerts": {
        "agent1": [
          {"type": "missing_owner_or_due", "item": "TC03", "after": tm["TC03:nodue"][0]},
          {"type": "missing_owner_or_due", "item": "TC04", "after": tm["TC04:defer"][0]},
        ],
        "agent1_should_stay_silent": ["N01", "N02", "N03"]
      }
    }


build({"id": "C1", "date": "2026-11-05", "topic": "플리마켓 첫 기획"}, SCRIPT, spec, 3101)
