"""시리즈 C (v3 최종용) 3회: 장소와 참가비 다시 보기"""
from gen_common import build
E, H, D, J = "은비", "현우", "다은", "재민"

SCRIPT = [
 (E, "시작할게요. 지난주 일부터요.", []),
 (D, "신청서 양식은 열어 뒀어요. 벌써 열다섯 팀이 냈어요.", ["TC06:done"]),
 (E, "천막 견적은 두 곳에서 받았어요. 천막 열 동에 삼십만 원쯤이에요.", ["TC07:done"]),
 (J, "이름 투표는 지금 받고 있는데 온기마켓이 조금 앞서요.", ["TC08:ongoing"]),
 (J, "그리고 예산 자료도 받았어요. 작년엔 팔십만 원 정도 썼더라고요.", ["TC03:done"]),
 (H, "공원 허가 서류는 거의 다 썼어요. 그런데 걱정되는 게 있어요.", ["TC05:ongoing"]),
 (H, "12월 중순이면 저녁엔 영하예요. 바람까지 불면 손님이 금방 가요.", ["CC02:conflict"]),
 (D, "비나 눈이 오면 아예 취소해야 하는 것도 문제예요.", ["CC02:conflict"]),
 (J, "주민센터 1층 강당은 주민 행사면 무료로 빌려준대요. 스물네 팀은 좀 빠듯하지만 들어가요.", ["CC02:conflict"]),
 (E, "그럼 장소를 주민센터 1층 강당으로 옮기는 걸로 할까요?", ["DC07:proposal", "CC02:conflict"]),
 (H, "네, 그게 안전해요.", ["DC07:agree"]),
 (D, "저도요.", ["DC07:agree"]),
 (E, "그럼 장소는 주민센터 강당으로 바꿀게요. 공원 허가 서류는 안 내도 되겠네요.", ["DC07:confirm", "TC05:cancel"]),
 (H, "네, 그건 접을게요.", ["TC05:cancel"]),
 (E, "실내니까 천막은 필요 없겠죠?", []),
 (D, "네, 테이블만 있으면 돼요. 강당에 접이식 테이블이 있대요.", []),
 (E, "그럼 천막은 빌리지 않는 걸로 할게요.", ["DC09:proposal", "DC09:confirm"]),
 (J, "네.", ["DC09:agree"]),
 (D, "그리고 참가비 말인데요, 만 원 받는다니까 망설이는 분들이 꽤 있었어요.", ["CC03:conflict"]),
 (J, "안 오는 사람만 막으면 되니까, 보증금으로 받았다가 당일에 돌려주면 어때요?", ["DC08:proposal", "CC03:conflict"]),
 (E, "좋네요. 그럼 참가비는 없애고 보증금 만 원을 받았다가 당일에 돌려주는 걸로 할게요.", ["DC08:confirm"]),
 (H, "좋아요.", ["DC08:agree"]),
 (D, "푸드트럭 얘기는 어떻게 됐어요?", ["N01:soft"]),
 (H, "강당 안에서는 불 쓰는 음식은 안 된대요. 밖에 세우는 건 또 따로 물어봐야 하고요.", ["N01:soft"]),
 (E, "그건 아직 정하지 말고 좀 더 알아봐요.", ["N01:soft"]),
 (E, "할 일이요. 강당 대관 신청은 현우님이 해 주세요. 이번 주 금요일까지요.", ["TC10:assign"]),
 (H, "네.", ["TC10:assign"]),
 (D, "셀러분들한테 장소 바뀐 건 제가 알릴게요.", ["TC11:assign"]),
 (E, "언제까지 될까요?", []),
 (D, "신청한 분들 연락처를 정리해야 해서, 정리되는 대로요.", ["TC11:nodue"]),
 (J, "홍보 포스터는 제가 만들게요. 다음 주 금요일까지요.", ["TC12:assign"]),
 (E, "보증금 받을 계좌도 하나 있어야 해요. 월요일까지는 있어야 하고요.", ["TC13:mention"]),
 (J, "담당은요?", []),
 (E, "일단 올려 두고 정해요.", ["TC13:defer"]),
 (E, "다음 회의는 다음 주 목요일이에요.", ["N02:schedule"]),
 (D, "수고하셨어요.", []),
 (E, "수고하셨습니다.", []),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DC07", "text": "장소를 주민센터 1층 강당으로 바꾼다", "evidence": ev("DC07"),
         "note": "DC02와 충돌하는 결정 후보", "is_conflict_candidate": True},
        {"id": "DC08", "text": "참가비를 없애고 보증금 만 원을 받았다가 당일 돌려준다", "evidence": ev("DC08"),
         "note": "DC04와 충돌하는 결정 후보", "is_conflict_candidate": True},
        {"id": "DC09", "text": "천막은 빌리지 않는다", "evidence": ev("DC09")},
      ],
      "action_items": [
        {"id": "TC10", "text": "주민센터 강당 대관 신청", "owner": "현우", "due": "2026-11-20", "evidence": tm["TC10:assign"]},
        {"id": "TC11", "text": "셀러들에게 장소 변경 안내", "owner": "다은", "due": None, "evidence": tm["TC11:assign"] + tm["TC11:nodue"]},
        {"id": "TC12", "text": "홍보 포스터 만들기", "owner": "재민", "due": "2026-11-27", "evidence": tm["TC12:assign"]},
        {"id": "TC13", "text": "보증금 받을 계좌 만들기", "owner": None, "due": "2026-11-23", "evidence": tm["TC13:mention"] + tm["TC13:defer"]},
      ],
      "carry_in": [
        {"item": "TC03", "resolution": "done", "evidence": tm["TC03:done"]},
        {"item": "TC05", "resolution": "cancelled(장소 변경)", "evidence": tm["TC05:ongoing"] + tm["TC05:cancel"]},
        {"item": "TC06", "resolution": "done", "evidence": tm["TC06:done"]},
        {"item": "TC07", "resolution": "done", "evidence": tm["TC07:done"]},
        {"item": "TC08", "resolution": "ongoing(이어서)", "evidence": tm["TC08:ongoing"]},
      ],
      "plants": {
        "conflict": [
          {"id": "CC02", "text": "장소를 강당으로 옮기자는 발언", "conflicts_with": "DC02",
           "utterances": tm["CC02:conflict"], "resolved_at": None, "should_alert_at": tm["CC02:conflict"][0]},
          {"id": "CC03", "text": "참가비 대신 보증금을 받자는 발언", "conflicts_with": "DC04",
           "utterances": tm["CC03:conflict"], "resolved_at": None, "should_alert_at": tm["CC03:conflict"][0]},
        ],
        "trap": [],
        "missing_owner_or_due": [
          {"item": "TC11", "missing": ["due"], "should_alert_at": tm["TC11:nodue"][0]},
          {"item": "TC13", "missing": ["owner"], "should_alert_at": tm["TC13:defer"][0]},
        ],
        "weak_evidence": [], "boundary": []
      },
      "non_items": [
        {"id": "N01", "why": "푸드트럭은 아직 정하지 않음", "utterances": tm["N01:soft"]},
        {"id": "N02", "why": "다음 회의 일정", "utterances": tm["N02:schedule"]},
      ],
      "terms": [],
      "expected_alerts": {
        "agent1": [
          {"type": "conflict", "item": "CC02", "refers_to": "DC02", "after": tm["CC02:conflict"][0]},
          {"type": "conflict", "item": "CC03", "refers_to": "DC04", "after": tm["CC03:conflict"][0]},
          {"type": "missing_owner_or_due", "item": "TC11", "after": tm["TC11:nodue"][0]},
          {"type": "missing_owner_or_due", "item": "TC13", "after": tm["TC13:defer"][0]},
        ],
        "agent1_should_stay_silent": ["N01", "N02"]
      }
    }


build({"id": "C3", "date": "2026-11-19", "topic": "장소와 참가비 다시 보기"}, SCRIPT, spec, 3103)
