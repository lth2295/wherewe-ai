"""시리즈 H (#80·#82 뒤 ①·② 다시 재기 최종용): 동네 풋살 동호회 운영진의 겨울 실내 리그 준비 회의.
기준과 셈을 고정한 뒤에 만들었다 (docs/SERIES_H_EVAL.md). LLM 초안 → 저장소 주인 검토·확정.
미룬 말투는 ① 지시문 예시·시리즈 G 대본과 다른 말로 쓴다 (SERIES_H_EVAL.md 2절)."""
from gen_common import build
I, B, C, R = "이안", "보람", "찬우", "하율"   # 이안: 운영진 대표(진행), 보람: 총무, 찬우: 경기 운영, 하율: 구장·장비

SCRIPT = [
 (I, "다들 오셨네요. 오늘은 겨울 실내 리그 큰 틀부터 정해 봐요.", []),
 (R, "작년 겨울엔 운동장이 얼어서 두 달 넘게 공을 못 찼어요.", []),
 (C, "실내 구장을 빌려서 토요일 오후에 몰아서 하면 어때요?", ["DH01:proposal"]),
 (I, "그럼 리그는 매주 토요일 오후 2시부터 6시까지 실내 구장에서 해요.", ["DH01:confirm"]),
 (R, "좋아요.", ["DH01:agree"]),
 (B, "몇 팀이나 받을까요? 문의는 여덟 팀 정도 왔어요.", ["DH02:proposal"]),
 (I, "구장 시간을 생각하면 여섯 팀이 맞겠어요. 참가팀은 여섯 팀으로 해요.", ["DH02:confirm"]),
 (C, "네.", ["DH02:agree"]),
 (B, "참가비는 구장비를 나누면 팀당 15만 원이면 될 것 같아요.", ["DH03:proposal"]),
 (I, "참가비는 팀당 15만 원으로 해요.", ["DH03:confirm"]),
 (R, "괜찮네요.", ["DH03:agree"]),
 (C, "경기 시간은 전후반 각 20분이면 어때요?", ["DH04:proposal"]),
 (I, "전후반 20분씩으로 가요.", ["DH04:confirm"]),
 (B, "알겠어요.", ["DH04:agree"]),
 (R, "구장 대관 계약은 제가 금요일까지 하고 올게요.", ["TH01:assign"]),
 (C, "대진표는 제가 짤게요.", ["TH02:assign"]),
 (I, "언제까지 가능할까요?", []),
 (C, "구장 쪽 시간표를 받아 봐야 해서 날짜는 아직 못 정하겠어요.", ["TH02:nodue"]),
 (C, "우승팀 상금도 있으면 좋겠어요.", ["NH01:soft"]),
 (B, "참가비에서 얼마가 남을지 봐야 알 것 같아요.", ["NH01:soft"]),
 (I, "상금은 오늘 정하지 말고 리그 중반쯤 보죠.", ["NH01:soft"]),
 (R, "구장 쓸 때 다치는 사람 안 나오게 저희가 늘 눈여겨볼게요.", ["NH02:attitude"]),
 (I, "참가팀 모집 글을 동네 커뮤니티 카페에 올려야 해요. 해 주실 분 있어요?", ["TH03:ask"]),
 (B, "그거 제가 올릴게요.", ["TH03:reply"]),
 (I, "할 일 정리하면, 리그용 공 다섯 개를 이번 달 20일까지 사야 해요.", ["TH04:mention"]),
 (R, "공은 누가 사요?", []),
 (I, "맡을 사람은 다음 모임 때 보죠. 일단 적어만 둘게요.", ["TH04:defer"]),
 (I, "다음 모임은 다음 주 월요일 저녁 8시예요.", ["NH03:schedule"]),
 (B, "수고하셨어요.", []),
]


def spec(tm, ev):
    return {
      "decisions": [
        {"id": "DH01", "text": "리그는 매주 토요일 오후 2시~6시에 실내 구장에서 한다", "evidence": ev("DH01")},
        {"id": "DH02", "text": "참가팀은 여섯 팀으로 한다", "evidence": ev("DH02")},
        {"id": "DH03", "text": "참가비는 팀당 15만 원으로 한다", "evidence": ev("DH03")},
        {"id": "DH04", "text": "경기 시간은 전후반 각 20분으로 한다", "evidence": ev("DH04")},
      ],
      "action_items": [
        {"id": "TH01", "text": "실내 구장 대관 계약", "owner": "하율", "due": "2027-01-08", "evidence": tm["TH01:assign"]},
        {"id": "TH02", "text": "리그 대진표 짜기", "owner": "찬우", "due": None, "evidence": tm["TH02:assign"] + tm["TH02:nodue"]},
        {"id": "TH03", "text": "참가팀 모집 글을 동네 커뮤니티 카페에 올리기", "owner": "보람", "due": None,
         "evidence": tm["TH03:ask"] + tm["TH03:reply"], "note": "이름 없이 요청하고 보람이 '그거 제가 올릴게요'로 받음 (담당은 보람, 기한만 빔)"},
        {"id": "TH04", "text": "리그용 공 다섯 개 사기", "owner": None, "due": "2027-01-20", "evidence": tm["TH04:mention"] + tm["TH04:defer"]},
      ],
      "carry_in": [],
      "plants": {
        "conflict": [],
        "trap": [],
        "missing_owner_or_due": [
          {"item": "TH02", "missing": ["due"], "should_alert_at": tm["TH02:nodue"][0], "note": "'언제까지 가능할까요?' 묻는 말 뒤"},
          {"item": "TH03", "missing": ["due"], "should_alert_at": tm["TH03:reply"][0], "note": "답한 사람이 담당. 담당 없음으로 알리면 틀림"},
          {"item": "TH04", "missing": ["owner"], "should_alert_at": tm["TH04:defer"][0], "owner_deferred": True,
           "note": "회의 끝 할 일 정리에 몰아 말하고 담당만 미룸 ('맡을 사람은 다음 모임 때 보죠')"},
        ],
        "weak_evidence": [], "boundary": []
      },
      "reply_owner": [{"item": "TH03", "owner": "보람", "utterances": tm["TH03:ask"] + tm["TH03:reply"]}],
      "non_items": [
        {"id": "NH01", "why": "우승 상금은 리그 중반에 보기로 함. 정하지 않음 (미룬 주제)", "utterances": tm["NH01:soft"], "deferred_topic": True},
        {"id": "NH02", "why": "'늘 눈여겨볼게요' 다짐. 구체적인 일이 아니다", "utterances": tm["NH02:attitude"], "attitude": True},
        {"id": "NH03", "why": "다음 모임 일정", "utterances": tm["NH03:schedule"]},
      ],
      "terms": [],
      "alias_scenes": [],
      "expected_alerts": {
        "agent1": [
          {"type": "missing_owner_or_due", "item": "TH02", "after": tm["TH02:nodue"][0]},
          {"type": "missing_owner_or_due", "item": "TH03", "after": tm["TH03:reply"][0]},
          {"type": "missing_owner_or_due", "item": "TH04", "after": tm["TH04:defer"][0]},
        ],
        "agent1_should_stay_silent": ["NH01", "NH02", "NH03"]
      }
    }


build({"id": "H1", "date": "2027-01-04", "topic": "겨울 실내 리그 첫 준비"}, SCRIPT, spec, 8101)
