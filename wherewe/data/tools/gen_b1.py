from gen_common import build
H, J, D, S = "하늘", "지우", "도윤", "소라"

SCRIPT = [
 (H, "안녕하세요, 운영진 첫 회의 시작할게요. 오늘은 모임 방식이랑 회비를 정해요.", []),
 (J, "네. 저는 장소 후보를 몇 군데 봐뒀어요.", []),
 (D, "저도 왔어요. 커피 한 잔만 시킬게요.", []),
 (S, "저도 준비됐어요.", []),
 (H, "먼저 모임을 얼마나 자주 할지요. 매주는 부담이고 한 달에 한 번은 열기가 식을 것 같아요.", []),
 (S, "책 한 권 읽는 데 보통 2주는 걸려서 격주가 맞는 것 같아요.", []),
 (D, "저도 격주요. 요일은 토요일이 낫죠? 직장인이 많으니까.", []),
 (J, "토요일 오후가 좋아요. 아침은 힘들어요.", []),
 (H, "그럼 격주 토요일 오후 2시로 하면 어때요?", ["DB01:proposal"]),
 (S, "좋아요.", ["DB01:agree"]),
 (D, "네.", ["DB01:agree"]),
 (J, "저도요.", ["DB01:agree"]),
 (H, "그럼 모임은 격주 토요일 오후 2시로 정할게요.", ["DB01:confirm"]),
 (H, "다음은 회비요. 장소 대관이나 간식이 필요하잖아요.", []),
 (D, "카페에서 하면 음료값 정도만 있으면 되는데, 대관하면 더 들어요.", []),
 (J, "대관은 한 번에 오만 원쯤 해요. 열 명이면 인당 오천 원이에요.", []),
 (S, "그럼 회비는 월 오천 원 정도면 될까요?", []),
 (D, "월 단위로 걷는 게 편해요. 매번 걷으면 번거로우니까.", []),
 (H, "그럼 회비는 월 5천 원으로 하는 걸로 할게요.", ["DB02:proposal", "DB02:confirm"]),
 (S, "네.", ["DB02:agree"]),
 (J, "네.", ["DB02:agree"]),
 (H, "책은 어떻게 정할까요? 회장이 정하면 편하긴 한데.", []),
 (S, "취향이 다르니까 투표가 공평해요.", []),
 (D, "후보 세 권쯤 올리고 투표하면 되겠네요.", []),
 (J, "저도 투표가 좋아요.", ["DB03:agree"]),
 (H, "그럼 책은 투표로 정하는 걸로 할게요.", ["DB03:proposal", "DB03:confirm"]),
 (H, "그럼 할 일 정리해요. 모임 장소는 지우님이 섭외해주세요. 이번 주 토요일까지요.", ["TB01:assign"]),
 (J, "네, 알겠어요.", ["TB01:assign"]),
 (D, "회비 받을 계좌는 제가 개설할게요. 같은 날까지 할게요.", ["TB02:assign"]),
 (H, "고마워요. 그리고 투표 양식도 필요해요. 구글 폼으로 만들면 될 것 같아요.", ["TB03:mention"]),
 (S, "누가 하죠?", ["TB03:defer"]),
 (H, "일단 올려두고 나중에 정해요.", ["TB03:defer"]),
 (D, "계좌는 모임 전용으로 만드는 게 좋겠죠?", []),
 (H, "네, 그렇게 해요.", ["N01:part"]),
 (J, "단톡방은 만들었어요?", []),
 (S, "네, 어제 만들었어요. 초대 링크 공유할게요.", ["N02:soft"]),
 (H, "다음 회의는 2주 뒤 모임 전에 해요.", ["N03:schedule"]),
 (D, "알겠어요.", []),
 (J, "수고하셨어요.", []),
 (H, "수고하셨습니다.", []),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DB01", "text": "모임은 격주 토요일 오후 2시에 한다", "evidence": ev("DB01")},
        {"id": "DB02", "text": "회비는 월 5천 원으로 한다", "evidence": ev("DB02")},
        {"id": "DB03", "text": "읽을 책은 투표로 정한다", "evidence": ev("DB03")},
      ],
      "action_items": [
        {"id": "TB01", "text": "모임 장소 섭외", "owner": "지우", "due": "2026-10-10", "evidence": tm["TB01:assign"]},
        {"id": "TB02", "text": "회비 계좌 개설", "owner": "도윤", "due": "2026-10-10", "evidence": tm["TB02:assign"]},
        {"id": "TB03", "text": "투표 양식 만들기", "owner": None, "due": None, "evidence": tm["TB03:mention"] + tm["TB03:defer"]},
      ],
      "carry_in": [],
      "plants": {"conflict": [], "trap": [],
                 "missing_owner_or_due": [{"item": "TB03", "missing": ["owner", "due"], "should_alert_at": tm["TB03:defer"][0]}],
                 "weak_evidence": [], "boundary": []},
      "non_items": [
        {"id": "N01", "why": "계좌는 모임 전용으로 하자는 말. TB02의 세부", "utterances": tm["N01:part"]},
        {"id": "N02", "why": "초대 링크를 공유하겠다는 가벼운 말", "utterances": tm["N02:soft"]},
        {"id": "N03", "why": "다음 회의 일정", "utterances": tm["N03:schedule"]},
      ],
      "terms": [],
      "expected_alerts": {"agent1": [{"type": "missing_owner_or_due", "item": "TB03", "after": tm["TB03:defer"][0]}],
                          "agent1_should_stay_silent": ["N01", "N02", "N03"]}
    }

build({"id": "B1", "date": "2026-10-05", "topic": "모임 방식과 회비"}, SCRIPT, spec, 2005)
