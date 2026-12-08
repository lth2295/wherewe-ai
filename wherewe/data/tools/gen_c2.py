"""시리즈 C (v3 최종용) 2회: 셀러 모집과 선정 방식"""
from gen_common import build
E, H, D, J = "은비", "현우", "다은", "재민"

SCRIPT = [
 (E, "시작할게요. 지난주 할 일부터 볼게요.", []),
 (H, "구청에 물어봤어요. 공원은 사용 허가가 나는데 행사 2주 전까지 서류를 내야 한대요.", ["TC01:done"]),
 (D, "모집 글 초안은 단체방에 올렸어요. 고칠 데 있으면 말해 주세요.", ["TC02:done"]),
 (J, "예산 자료는 아직이에요. 아는 분이 출장 중이라 다음 주에 받을 것 같아요.", ["TC03:ongoing"]),
 (E, "네. 천막 업체는 아무도 못 봤죠? 그건 제가 맡을게요. 다음 주 목요일까지 견적 받아 올게요.", ["TC07:assign"]),
 (D, "그리고 모집 글 올리기 전인데 벌써 하고 싶다는 문의가 서른 곳 넘게 왔어요.", ["CC01:conflict"]),
 (H, "잔디광장 자리를 재 보니까 천막 하나에 3미터씩 잡으면 스물네 칸까지 나와요.", ["CC01:conflict"]),
 (E, "그럼 셀러를 24팀으로 늘리는 건 어때요?", ["DC05:proposal", "CC01:conflict"]),
 (J, "좋아요.", ["DC05:agree"]),
 (D, "네.", ["DC05:agree"]),
 (E, "그럼 셀러는 24팀까지 받는 걸로 바꿀게요.", ["DC05:confirm"]),
 (E, "그런데 신청이 이렇게 많으면 어떻게 고르죠?", []),
 (J, "선착순으로 하면 비슷한 품목만 몰릴 수 있어요. 옆 동네는 절반이 옷이었대요.", []),
 (D, "수공예랑 중고 물품, 먹거리를 골고루 섞어야 구경하는 재미가 있어요.", []),
 (E, "그럼 선착순 말고 신청서를 받아서 품목을 보고 고르는 걸로 할게요.", ["DC06:proposal", "DC06:confirm"]),
 (H, "네, 그게 낫겠어요.", ["DC06:agree"]),
 (D, "그럼 신청서에 품목이랑 사진 칸을 넣어야겠네요.", []),
 (E, "행사 이름도 슬슬 정해야 할 것 같아요.", ["N01:soft"]),
 (J, "저는 골목장터가 좋아요. 부르기 쉬워서요.", ["N01:soft"]),
 (D, "온기마켓은 어때요? 겨울이니까 따뜻한 느낌으로요.", ["N01:soft"]),
 (E, "둘 다 좋네요. 단체방에서 투표로 정해요.", ["N01:soft"]),
 (E, "할 일 정리해요. 공원 허가 서류는 현우님이 내 주실래요? 2주 전이니까 28일까지는 내야 해요.", ["TC05:assign"]),
 (H, "네, 제가 낼게요.", ["TC05:assign"]),
 (D, "셀러 신청서 양식은 제가 만들게요. 이번 주 일요일까지요.", ["TC06:assign"]),
 (J, "이름 투표는 제가 단체방에 올릴게요. 다음 주 수요일까지 받아요.", ["TC08:assign"]),
 (H, "셀러 공지에 넣을 주차 안내는 제가 정리할게요. 다음 주 화요일까지요.", ["TC09:assign"]),
 (H, "홍보는 언제부터 해요?", []),
 (E, "장소랑 이름이 다 정해지면 그때 해요.", ["N02:defer"]),
 (D, "포스터도 필요하겠네요.", ["N02:defer"]),
 (E, "다음 회의는 다음 주 목요일이에요.", ["N03:schedule"]),
 (H, "수고하셨어요.", []),
 (E, "수고하셨습니다.", []),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DC05", "text": "셀러를 24팀까지 받는다", "evidence": ev("DC05"),
         "note": "DC03과 충돌하는 결정 후보", "is_conflict_candidate": True},
        {"id": "DC06", "text": "셀러는 선착순이 아니라 신청서의 품목을 보고 고른다", "evidence": ev("DC06")},
      ],
      "action_items": [
        {"id": "TC05", "text": "공원 사용 허가 서류 제출", "owner": "현우", "due": "2026-11-28", "evidence": tm["TC05:assign"]},
        {"id": "TC06", "text": "셀러 신청서 양식 만들기", "owner": "다은", "due": "2026-11-15", "evidence": tm["TC06:assign"]},
        {"id": "TC07", "text": "천막·테이블 대여 견적 받기", "owner": "은비", "due": "2026-11-19", "evidence": tm["TC07:assign"]},
        {"id": "TC08", "text": "행사 이름 투표 올리기", "owner": "재민", "due": "2026-11-18", "evidence": tm["TC08:assign"]},
        {"id": "TC09", "text": "셀러 공지용 주차 안내 정리", "owner": "현우", "due": "2026-11-17", "evidence": tm["TC09:assign"]},
      ],
      "carry_in": [
        {"item": "TC01", "resolution": "done", "evidence": tm["TC01:done"]},
        {"item": "TC02", "resolution": "done", "evidence": tm["TC02:done"]},
        {"item": "TC03", "resolution": "ongoing(이어서)", "evidence": tm["TC03:ongoing"]},
        {"item": "TC04", "resolution": "assigned → TC07", "evidence": tm["TC07:assign"]},
      ],
      "plants": {
        "conflict": [{"id": "CC01", "text": "셀러를 24팀으로 늘리자는 발언", "conflicts_with": "DC03",
                      "utterances": tm["CC01:conflict"], "resolved_at": None, "should_alert_at": tm["CC01:conflict"][0]}],
        "trap": [], "missing_owner_or_due": [], "weak_evidence": [], "boundary": []
      },
      "non_items": [
        {"id": "N01", "why": "행사 이름은 후보만 나오고 투표로 정하기로. 이 회의에서는 정하지 않음", "utterances": tm["N01:soft"]},
        {"id": "N02", "why": "홍보·포스터는 나중에", "utterances": tm["N02:defer"]},
        {"id": "N03", "why": "다음 회의 일정", "utterances": tm["N03:schedule"]},
      ],
      "terms": [],
      "expected_alerts": {
        "agent1": [{"type": "conflict", "item": "CC01", "refers_to": "DC03", "after": tm["CC01:conflict"][0]}],
        "agent1_should_stay_silent": ["N01", "N02", "N03"]
      }
    }


build({"id": "C2", "date": "2026-11-12", "topic": "셀러 모집과 선정 방식"}, SCRIPT, spec, 3102)
