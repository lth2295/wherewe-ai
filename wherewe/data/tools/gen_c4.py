"""시리즈 C (v3 최종용) 4회: 마무리 점검"""
from gen_common import build
E, H, D, J = "은비", "현우", "다은", "재민"

SCRIPT = [
 (E, "시작할게요. 이제 2주 남았어요. 지난주 일부터요.", []),
 (H, "강당 대관 승인 났어요. 오전 10시부터 오후 5시까지 쓸 수 있어요.", ["TC10:done"]),
 (D, "셀러분들께 장소 바뀐 거 다 알렸어요. 두 팀이 강당은 좁다고 빠졌어요.", ["TC11:done"]),
 (J, "보증금 계좌는 제가 만들었어요. 번호는 단체방에 올렸어요.", ["TC13:done"]),
 (J, "포스터는 시안 두 개까지 만들었는데 이름이 안 정해져서 마무리를 못 했어요.", ["TC12:ongoing"]),
 (E, "맞다, 이름 투표는요?", []),
 (J, "마감했어요. 온기마켓이 열두 표, 골목장터가 일곱 표예요.", ["TC08:done"]),
 (E, "그럼 행사 이름은 온기마켓으로 정할게요.", ["DC10:proposal", "DC10:confirm"]),
 (D, "좋아요. 겨울 장터랑 잘 어울려요.", ["DC10:agree"]),
 (H, "네.", ["DC10:agree"]),
 (E, "운영 시간도 정해요. 강당은 10시부터 쓸 수 있죠?", []),
 (H, "네. 셀러들이 자리 잡는 데 한 시간은 걸릴 거예요.", []),
 (D, "끝나는 건 네 시가 좋아요. 해가 일찍 져서 그 뒤엔 사람이 없어요.", []),
 (E, "그럼 운영 시간은 오전 11시부터 오후 4시까지로 할게요.", ["DC11:proposal", "DC11:confirm"]),
 (J, "네.", ["DC11:agree"]),
 (E, "빠진 두 팀 자리는요?", []),
 (D, "신청했는데 떨어진 분들이 기다리고 있어요. 그분들께 먼저 연락하면 돼요.", ["DC12:proposal"]),
 (E, "그럼 빈자리 두 곳은 대기 명단 순서대로 채우는 걸로 할게요.", ["DC12:confirm"]),
 (H, "좋아요.", ["DC12:agree"]),
 (H, "그리고 행사 사진 올릴 SNS 계정은 만들어요?", ["N01:soft"]),
 (D, "만들면 좋긴 한데 누가 계속 관리할지가 문제예요.", ["N01:soft"]),
 (E, "그건 행사 끝나고 반응 보고 정해요.", ["N01:soft"]),
 (D, "푸드트럭은 결국 어떻게 해요?", ["N02:soft"]),
 (H, "주민센터에 물어봤는데 건물 앞 주차장에 세우는 건 된대요. 다만 업체를 아직 못 구했어요.", ["N02:soft"]),
 (E, "업체가 구해지면 그때 정해요. 안 되면 이번엔 없이 가요.", ["N02:soft"]),
 (E, "할 일 정리해요. 대기 명단 두 팀 연락은 다은님이 해 주세요. 금요일까지요.", ["TC14:assign"]),
 (D, "네.", ["TC14:assign"]),
 (J, "포스터는 이름 넣어서 다음 주 수요일까지 인쇄할게요.", ["TC15:assign"]),
 (E, "당일 진행 순서표는 제가 짤게요. 행사 사흘 전까지요.", ["TC16:assign"]),
 (H, "동네 단톡방이랑 아파트 게시판 홍보는 제가 할게요.", ["TC17:assign"]),
 (E, "언제부터 올릴까요?", []),
 (H, "포스터 나오는 대로 올릴게요.", ["TC17:nodue"]),
 (E, "다음 회의는 행사 전날 저녁에 짧게 해요.", ["N03:schedule"]),
 (J, "수고하셨어요.", []),
 (E, "수고하셨습니다.", []),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DC10", "text": "행사 이름은 온기마켓으로 한다", "evidence": ev("DC10")},
        {"id": "DC11", "text": "운영 시간은 오전 11시부터 오후 4시까지로 한다", "evidence": ev("DC11")},
        {"id": "DC12", "text": "빈자리 두 곳은 대기 명단 순서대로 채운다", "evidence": ev("DC12")},
      ],
      "action_items": [
        {"id": "TC14", "text": "대기 명단 두 팀에 연락", "owner": "다은", "due": "2026-11-27", "evidence": tm["TC14:assign"]},
        {"id": "TC15", "text": "포스터 최종본 인쇄", "owner": "재민", "due": "2026-12-02", "evidence": tm["TC15:assign"]},
        {"id": "TC16", "text": "당일 진행 순서표 작성", "owner": "은비", "due": "2026-12-09", "evidence": tm["TC16:assign"]},
        {"id": "TC17", "text": "동네 단톡방·아파트 게시판 홍보", "owner": "현우", "due": None, "evidence": tm["TC17:assign"] + tm["TC17:nodue"]},
      ],
      "carry_in": [
        {"item": "TC08", "resolution": "done", "evidence": tm["TC08:done"]},
        {"item": "TC10", "resolution": "done", "evidence": tm["TC10:done"]},
        {"item": "TC11", "resolution": "done", "evidence": tm["TC11:done"]},
        {"item": "TC12", "resolution": "ongoing(이어서, 인쇄는 TC15)", "evidence": tm["TC12:ongoing"]},
        {"item": "TC13", "resolution": "done(재민)", "evidence": tm["TC13:done"]},
      ],
      "plants": {
        "conflict": [], "trap": [],
        "missing_owner_or_due": [{"item": "TC17", "missing": ["due"], "should_alert_at": tm["TC17:nodue"][0]}],
        "weak_evidence": [], "boundary": []
      },
      "non_items": [
        {"id": "N01", "why": "SNS 계정은 행사 뒤에 정하기로", "utterances": tm["N01:soft"]},
        {"id": "N02", "why": "푸드트럭은 업체가 구해지면 정하기로. 정하지 않음", "utterances": tm["N02:soft"]},
        {"id": "N03", "why": "다음 회의 일정", "utterances": tm["N03:schedule"]},
      ],
      "terms": [],
      "expected_alerts": {
        "agent1": [{"type": "missing_owner_or_due", "item": "TC17", "after": tm["TC17:nodue"][0]}],
        "agent1_should_stay_silent": ["N01", "N02", "N03"]
      }
    }


build({"id": "C4", "date": "2026-11-26", "topic": "마무리 점검"}, SCRIPT, spec, 3104)
