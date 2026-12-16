"""시리즈 G (①·② 다시 재기 최종용): 아파트 단지 관리사무소와 입주자대표의 겨울철 단지 관리 회의.
기준과 셈을 고정한 뒤에 만들었다 (docs/SERIES_G_EVAL.md). LLM 초안 → 저장소 주인 검토·확정."""
from gen_common import build
S, D, Y, K = "세아", "동하", "유진", "경민"   # 세아: 입주자대표회장(진행), 동하: 관리사무소장, 유진: 관리사무소 직원, 경민: 동대표

SCRIPT = [
 (S, "다들 오셨죠? 오늘은 겨울철 단지 관리 큰 틀부터 정할게요.", []),
 (D, "작년엔 눈 오고 나서 아침 8시에 치우기 시작해서 출근길 민원이 많았어요.", []),
 (Y, "새벽에 미리 치우면 좋겠는데, 조금 내릴 때마다 나가면 사람이 모자라요.", ["DG01:proposal"]),
 (S, "그럼 눈이 3센티 이상 쌓이면 새벽 5시에 제설을 시작해요.", ["DG01:confirm"]),
 (D, "네, 그렇게 하겠습니다.", ["DG01:agree"]),
 (K, "지하주차장 방문 차량 얘기도 해야 해요. 외부 차가 며칠씩 세워 두는 일이 있어요.", ["DG02:proposal"]),
 (S, "방문 주차는 하루 4시간까지로 해요.", ["DG02:confirm"]),
 (Y, "좋아요.", ["DG02:agree"]),
 (K, "분리수거 요일도 겨울엔 다시 봐야 해요. 지금은 매일 열어 두니까 아무 때나 내놔서 지저분해요.", ["DG03:proposal"]),
 (S, "분리수거는 매주 화요일하고 금요일 저녁 6시부터 10시까지만 해요.", ["DG03:confirm"]),
 (D, "네.", ["DG03:agree"]),
 (Y, "경로당 난방은 작년처럼 하면 될까요?", []),
 (S, "경로당 난방은 오전 9시부터 오후 6시까지 틀어요.", ["DG04:proposal", "DG04:confirm"]),
 (K, "알겠어요.", ["DG04:agree"]),
 (K, "놀이터 바닥도 깨진 데가 많아서 바꿔야 할 것 같은데요.", ["NG01:soft"]),
 (D, "그건 장기수선충당금으로 할 수 있는지 봐야 해서 금방 정하긴 어려워요.", ["NG01:soft"]),
 (S, "놀이터는 예산 확인하고 다음에 다시 얘기해요.", ["NG01:soft"]),
 (D, "주차 민원은 저희가 계속 신경 쓰겠습니다.", ["NG03:attitude"]),
 (S, "할 일 정할게요. 염화칼슘은 유진 씨가 금요일까지 20포대 주문해 주세요.", ["TG01:assign"]),
 (Y, "네, 오늘 업체에 연락할게요.", ["TG01:assign"]),
 (S, "방문 주차 4시간 안내문을 엘리베이터마다 붙여야 해요. 누가 해 주실 수 있어요?", ["TG02:ask"]),
 (K, "네, 제가 할게요.", ["TG02:reply"]),
 (D, "제설용 송풍기는 제가 업체 불러서 점검받을게요.", ["TG03:assign"]),
 (S, "언제까지 될까요?", []),
 (D, "업체 일정을 봐야 해서 날짜는 아직 모르겠어요.", ["TG03:nodue"]),
 (S, "그리고 분리수거장 조명도 나간 게 있어서 다음 주 수요일까지는 바꿔야 해요.", ["TG04:mention"]),
 (K, "그건 누가 하죠?", []),
 (S, "일단 적어 두고 담당은 다음 회의에서 정해요.", ["TG04:defer"]),
 (S, "다음 회의도 월요일 저녁 7시예요.", ["NG02:schedule"]),
 (Y, "수고하셨습니다.", []),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DG01", "text": "눈이 3cm 이상 쌓이면 새벽 5시에 제설을 시작한다", "evidence": ev("DG01")},
        {"id": "DG02", "text": "지하주차장 방문 차량 주차는 하루 4시간까지로 한다", "evidence": ev("DG02")},
        {"id": "DG03", "text": "분리수거는 매주 화·금 저녁 6시~10시에만 한다", "evidence": ev("DG03")},
        {"id": "DG04", "text": "경로당 난방은 오전 9시부터 오후 6시까지 가동한다", "evidence": ev("DG04"),
         "note": "이유를 말하지 않고 정한 결정"},
      ],
      "action_items": [
        {"id": "TG01", "text": "염화칼슘 20포대 주문", "owner": "유진", "due": "2026-12-04", "evidence": tm["TG01:assign"]},
        {"id": "TG02", "text": "방문 주차 안내문 엘리베이터에 붙이기", "owner": "경민", "due": None, "evidence": tm["TG02:ask"] + tm["TG02:reply"],
         "note": "이름 없이 요청하고 경민이 '네, 제가 할게요'로 받음 (담당은 경민, 기한만 빔)"},
        {"id": "TG03", "text": "제설용 송풍기 업체 점검", "owner": "동하", "due": None, "evidence": tm["TG03:assign"] + tm["TG03:nodue"]},
        {"id": "TG04", "text": "분리수거장 조명 교체", "owner": None, "due": "2026-12-09", "evidence": tm["TG04:mention"] + tm["TG04:defer"]},
      ],
      "carry_in": [],
      "plants": {
        "conflict": [],
        "trap": [],
        "missing_owner_or_due": [
          {"item": "TG02", "missing": ["due"], "should_alert_at": tm["TG02:reply"][0], "note": "답한 사람이 담당. 담당 없음으로 알리면 틀림"},
          {"item": "TG03", "missing": ["due"], "should_alert_at": tm["TG03:nodue"][0], "note": "'언제까지 될까요?' 묻는 말 뒤"},
          {"item": "TG04", "missing": ["owner"], "should_alert_at": tm["TG04:defer"][0], "note": "회의 끝 할 일 정리에 몰아 말하고 담당을 미룸"},
        ],
        "weak_evidence": [], "boundary": []
      },
      "reply_owner": [{"item": "TG02", "owner": "경민", "utterances": tm["TG02:ask"] + tm["TG02:reply"]}],
      "non_items": [
        {"id": "NG01", "why": "놀이터 바닥 교체는 예산 확인 뒤 다시 얘기. 정하지 않음 (미결 주제)", "utterances": tm["NG01:soft"]},
        {"id": "NG02", "why": "다음 회의 일정", "utterances": tm["NG02:schedule"]},
        {"id": "NG03", "why": "'계속 신경 쓰겠습니다' 태도 표현. 할 일이 아니다", "utterances": tm["NG03:attitude"], "attitude": True},
      ],
      "terms": [],
      "alias_scenes": [],
      "expected_alerts": {
        "agent1": [
          {"type": "missing_owner_or_due", "item": "TG02", "after": tm["TG02:reply"][0]},
          {"type": "missing_owner_or_due", "item": "TG03", "after": tm["TG03:nodue"][0]},
          {"type": "missing_owner_or_due", "item": "TG04", "after": tm["TG04:defer"][0]},
        ],
        "agent1_should_stay_silent": ["NG01", "NG02", "NG03"]
      }
    }


build({"id": "G1", "date": "2026-11-30", "topic": "겨울철 단지 관리 첫 회의"}, SCRIPT, spec, 7101)
