"""시리즈 D (v4 최종용) 4회: 새 기수 전 마무리"""
from gen_common import build
S, Y, O, H = "수빈", "예린", "도윤", "성호"

SCRIPT = [
 (S, "시작할게요. 다음 주에 새 기수가 들어오니까 오늘 마무리해요.", []),
 (O, "버디 매칭 열 명 다 끝났어요.", ["TD05:done"]),
 (O, "실습 과제 후보도 세 개 뽑았는데요, 걱정이 하나 있어요.", ["TD08:done"]),
 (O, "과제를 준비하고 봐 줄 선배 시간이 생각보다 많이 들어요. 신입은 실제 코드랑 상관없는 걸 만들게 되고요.", ["CD04:conflict"]),
 (H, "차라리 우리 팀 코드 리뷰에 신입을 같이 넣는 게 어때요? 실제 일을 보면서 배우니까요.", ["DD10:proposal", "CD04:conflict"]),
 (S, "그럼 실습 과제는 빼고, 대신 2주 차부터 팀 코드 리뷰에 참여하는 걸로 바꿀게요.", ["DD10:confirm"]),
 (Y, "좋아요.", ["DD10:agree"]),
 (S, "수습 평가 날짜는 인사팀이 이미 6주 차로 정해 둬서, 제가 따로 맞출 일은 없어졌어요.", ["TD10:cancel"]),
 (Y, "과제가 빠지면 6주까지는 필요 없을 것 같아요. 과제 때문에 늘린 거였잖아요.", ["CD05:conflict"]),
 (H, "마지막 주는 평가 준비만 하게 될 텐데, 그건 버디랑 하면 돼요.", ["CD05:conflict"]),
 (S, "그럼 온보딩 기간은 5주로 줄일게요.", ["DD11:proposal", "DD11:confirm"]),
 (O, "네.", ["DD11:agree"]),
 (Y, "일정표는 6주로 짜 놨는데 5주로 다시 고칠게요.", ["TD09:ongoing"]),
 (S, "웰컴 키트는 예산을 보니 이번 기수엔 어렵겠어요. 이번엔 만들지 않을게요.", ["DD12:proposal", "DD12:confirm"]),
 (O, "아쉽지만 네.", ["DD12:agree"]),
 (O, "신입 발표회는요?", ["N01:soft"]),
 (S, "이번 기수가 끝나 보고 다시 얘기해요.", ["N01:soft"]),
 (S, "할 일 정리할게요. 5주 일정표는 예린님이 고쳐서 금요일까지 위키에 올려 주세요.", ["TD11:assign"]),
 (Y, "네.", ["TD11:assign"]),
 (O, "다음 기수 버디 신청은 제가 받을게요.", ["TD12:assign"]),
 (S, "언제까지 받을까요?", []),
 (O, "이번 기수 버디들 얘기를 좀 듣고 나서 열고 싶어요.", ["TD12:nodue"]),
 (S, "코드 리뷰 참여 안내도 써야 해요. 다음 주 월요일까지는 있어야 하고요.", ["TD13:mention"]),
 (H, "담당은 누구로 할까요?", []),
 (S, "일단 올려 두고 정해요.", ["TD13:defer"]),
 (S, "다음 회의는 새 기수 들어오고 2주 뒤에 해요.", ["N02:schedule"]),
 (H, "수고하셨습니다.", []),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DD10", "text": "실습 과제는 빼고 2주 차부터 팀 코드 리뷰에 참여한다", "evidence": ev("DD10"),
         "note": "DD08과 충돌하는 결정 후보", "is_conflict_candidate": True},
        {"id": "DD11", "text": "온보딩 기간은 5주로 줄인다", "evidence": ev("DD11"),
         "note": "DD07과 충돌하는 결정 후보 (DD01 → DD07 → DD11)", "is_conflict_candidate": True},
        {"id": "DD12", "text": "웰컴 키트는 이번 기수에는 만들지 않는다", "evidence": ev("DD12"),
         "note": "D2 에서 미결로 남은 주제를 정함"},
      ],
      "action_items": [
        {"id": "TD11", "text": "5주 일정표를 고쳐 위키에 올리기", "owner": "예린", "due": "2026-11-27", "evidence": tm["TD11:assign"]},
        {"id": "TD12", "text": "다음 기수 버디 신청 받기", "owner": "도윤", "due": None, "evidence": tm["TD12:assign"] + tm["TD12:nodue"]},
        {"id": "TD13", "text": "코드 리뷰 참여 안내 작성", "owner": None, "due": "2026-11-30", "evidence": tm["TD13:mention"] + tm["TD13:defer"]},
      ],
      "carry_in": [
        {"item": "TD05", "resolution": "done", "evidence": tm["TD05:done"]},
        {"item": "TD08", "resolution": "done(과제는 DD10 으로 빠짐)", "evidence": tm["TD08:done"]},
        {"item": "TD09", "resolution": "ongoing(5주로 고침, 이어서 TD11)", "evidence": tm["TD09:ongoing"]},
        {"item": "TD10", "resolution": "cancelled(인사팀이 이미 정함)", "evidence": tm["TD10:cancel"]},
      ],
      "plants": {
        "conflict": [
          {"id": "CD04", "text": "실습 과제 대신 코드 리뷰에 넣자는 발언", "conflicts_with": "DD08",
           "utterances": tm["CD04:conflict"], "resolved_at": None, "should_alert_at": tm["CD04:conflict"][0]},
          {"id": "CD05", "text": "기간을 다시 줄이자는 발언", "conflicts_with": "DD07",
           "utterances": tm["CD05:conflict"], "resolved_at": None, "should_alert_at": tm["CD05:conflict"][0]},
        ],
        "trap": [],
        "missing_owner_or_due": [
          {"item": "TD12", "missing": ["due"], "should_alert_at": tm["TD12:nodue"][0]},
          {"item": "TD13", "missing": ["owner"], "should_alert_at": tm["TD13:defer"][0]},
        ],
        "weak_evidence": [], "boundary": []
      },
      "non_items": [
        {"id": "N01", "why": "신입 발표회는 이번 기수가 끝난 뒤 다시. 정하지 않음", "utterances": tm["N01:soft"]},
        {"id": "N02", "why": "다음 회의 일정", "utterances": tm["N02:schedule"]},
      ],
      "terms": [],
      "expected_alerts": {
        "agent1": [
          {"type": "conflict", "item": "CD04", "refers_to": "DD08", "after": tm["CD04:conflict"][0]},
          {"type": "conflict", "item": "CD05", "refers_to": "DD07", "after": tm["CD05:conflict"][0]},
          {"type": "missing_owner_or_due", "item": "TD12", "after": tm["TD12:nodue"][0]},
          {"type": "missing_owner_or_due", "item": "TD13", "after": tm["TD13:defer"][0]},
        ],
        "agent1_should_stay_silent": ["N01", "N02"]
      }
    }


build({"id": "D4", "date": "2026-11-24", "topic": "새 기수 전 마무리"}, SCRIPT, spec, 4104)
