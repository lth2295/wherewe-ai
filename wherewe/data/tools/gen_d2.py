"""시리즈 D (v4 최종용) 2회: 설문 결과와 버디 운영"""
from gen_common import build
S, Y, O, H = "수빈", "예린", "도윤", "성호"

SCRIPT = [
 (S, "시작할게요. 지난주 할 일부터 볼게요.", []),
 (Y, "설문 정리했어요. 제일 많은 불만이 누구한테 물어봐야 할지 모르겠다는 거였어요.", ["TD01:done"]),
 (Y, "그런데 같은 팀 선배한테는 평가에 영향이 있을까 봐 오히려 묻기 어려웠다는 답이 꽤 많았어요.", ["CD01:conflict"]),
 (O, "버디 후보 명단은 열두 명 뽑아 놨어요.", ["TD02:done"]),
 (H, "위키 페이지 틀은 반쯤 만들었어요. 이번 주 안에 마저 할게요.", ["TD03:ongoing"]),
 (S, "계정 발급 확인은 담당이 없었죠?", []),
 (H, "그건 제가 맡을게요. IT팀에 물어보면 금방이에요.", ["TD04:assigned"]),
 (S, "고마워요. 그럼 아까 설문 얘기요. 버디를 같은 팀으로 하면 안 되겠네요.", ["CD01:conflict"]),
 (O, "다른 팀 선배로 붙이면 평가 걱정 없이 물어볼 수 있을 거예요. 회사 전체 분위기도 알 수 있고요.", ["DD05:proposal", "CD01:conflict"]),
 (S, "그럼 버디는 같은 팀이 아니라 다른 팀 선배로 바꿀게요.", ["DD05:confirm"]),
 (Y, "좋아요.", ["DD05:agree"]),
 (H, "네.", ["DD05:agree"]),
 (Y, "그런데 버디 하는 선배들이 자기 일도 바쁜데 시간을 낼 수 있을까요?", []),
 (O, "작년에 해 본 사람들이 제일 힘들어한 게 그거였어요. 티가 안 나는 일이라서요.", []),
 (S, "그럼 버디 활동은 주 1시간까지 업무 시간으로 인정하는 걸로 할게요.", ["DD06:proposal", "DD06:confirm"]),
 (O, "좋아요.", ["DD06:agree"]),
 (H, "첫날 오리엔테이션 말인데요, 재택하는 팀도 있으니 온라인으로 하는 건 어때요?", ["CD02:conflict"]),
 (Y, "첫날은 얼굴 보는 게 중요해요. 노트북도 그날 받아야 하고요.", ["CD02:conflict"]),
 (S, "첫날은 원래대로 대면으로 가요.", ["CD02:resolve"]),
 (Y, "신입한테 웰컴 키트 같은 걸 주면 어때요? 텀블러나 노트 같은 거요.", ["N01:soft"]),
 (S, "예산이 얼마나 되는지부터 봐야 할 것 같아요. 다음에 정해요.", ["N01:soft"]),
 (S, "할 일이요. 버디 매칭표는 도윤님이 금요일까지 만들어 주세요.", ["TD05:assign"]),
 (O, "네.", ["TD05:assign"]),
 (Y, "버디 가이드 문서는 제가 쓸게요. 다음 주 월요일까지요.", ["TD06:assign"]),
 (S, "팀장님들께 버디 시간 인정 공지는 제가 할게요.", ["TD07:assign"]),
 (O, "언제쯤 나가요?", []),
 (S, "인사팀이랑 문구를 맞춰야 해서 확답은 못 하겠어요.", ["TD07:nodue"]),
 (S, "다음 회의도 화요일 같은 시간이에요.", ["N02:schedule"]),
 (H, "수고하셨어요.", []),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DD05", "text": "버디는 같은 팀이 아니라 다른 팀 선배로 붙인다", "evidence": ev("DD05"),
         "note": "DD02와 충돌하는 결정 후보", "is_conflict_candidate": True},
        {"id": "DD06", "text": "버디 활동은 주 1시간까지 업무 시간으로 인정한다", "evidence": ev("DD06")},
      ],
      "action_items": [
        {"id": "TD05", "text": "버디 매칭표 작성", "owner": "도윤", "due": "2026-11-13", "evidence": tm["TD05:assign"]},
        {"id": "TD06", "text": "버디 가이드 문서 작성", "owner": "예린", "due": "2026-11-16", "evidence": tm["TD06:assign"]},
        {"id": "TD07", "text": "팀장들에게 버디 시간 인정 공지", "owner": "수빈", "due": None, "evidence": tm["TD07:assign"] + tm["TD07:nodue"]},
      ],
      "carry_in": [
        {"item": "TD01", "resolution": "done", "evidence": tm["TD01:done"]},
        {"item": "TD02", "resolution": "done", "evidence": tm["TD02:done"]},
        {"item": "TD03", "resolution": "ongoing(이어서)", "evidence": tm["TD03:ongoing"]},
        {"item": "TD04", "resolution": "assigned(성호)", "evidence": tm["TD04:assigned"]},
      ],
      "plants": {
        "conflict": [
          {"id": "CD01", "text": "버디를 같은 팀이 아닌 사람으로 하자는 발언", "conflicts_with": "DD02",
           "utterances": tm["CD01:conflict"], "resolved_at": None, "should_alert_at": tm["CD01:conflict"][0]},
          {"id": "CD02", "text": "첫날 오리엔테이션을 온라인으로 하자는 발언", "conflicts_with": "DD03",
           "utterances": tm["CD02:conflict"], "resolved_at": tm["CD02:resolve"][0], "should_alert_at": tm["CD02:conflict"][0],
           "note": "다시 꺼냈지만 원래 결정대로 감"},
        ],
        "trap": [],
        "missing_owner_or_due": [{"item": "TD07", "missing": ["due"], "should_alert_at": tm["TD07:nodue"][0]}],
        "weak_evidence": [], "boundary": []
      },
      "non_items": [
        {"id": "N01", "why": "웰컴 키트는 예산을 보고 다음에. 정하지 않음", "utterances": tm["N01:soft"]},
        {"id": "N02", "why": "다음 회의 일정", "utterances": tm["N02:schedule"]},
      ],
      "terms": [],
      "expected_alerts": {
        "agent1": [
          {"type": "conflict", "item": "CD01", "refers_to": "DD02", "after": tm["CD01:conflict"][0]},
          {"type": "conflict", "item": "CD02", "refers_to": "DD03", "after": tm["CD02:conflict"][0]},
          {"type": "missing_owner_or_due", "item": "TD07", "after": tm["TD07:nodue"][0]},
        ],
        "agent1_should_stay_silent": ["N01", "N02"]
      }
    }


build({"id": "D2", "date": "2026-11-10", "topic": "설문 결과와 버디 운영"}, SCRIPT, spec, 4102)
