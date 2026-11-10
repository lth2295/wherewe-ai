import json, os, glob

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "synthetic")
LABELS = {}
SCRIPTS = {}
for p in glob.glob(os.path.join(OUT, "[AB][0-9].labels.json")):
    mid = os.path.basename(p).split(".")[0]
    LABELS[mid] = json.load(open(p, encoding="utf-8"))
    SCRIPTS[mid] = [json.loads(l) for l in open(os.path.join(OUT, f"{mid}.script.jsonl"), encoding="utf-8")]


def flat(x):
    if isinstance(x, dict):
        return [i for v in x.values() for i in flat(v)]
    if isinstance(x, list):
        return [i for v in x for i in flat(v)]
    return [x]


def ref(mid, rid):
    L = LABELS[mid]
    for sec in ("decisions", "action_items"):
        for it in L[sec]:
            if it["id"] == rid:
                return flat(it["evidence"])
    for sec in ("conflict", "trap", "weak_evidence", "boundary"):
        for it in L["plants"].get(sec, []):
            if it["id"] == rid:
                return flat(it.get("utterances", []))
    for it in L.get("carry_in", []):
        if it["item"] == rid:
            return flat(it["evidence"])
    raise KeyError((mid, rid))


def find(mid, sub):
    hits = [u["id"] for u in SCRIPTS[mid] if sub in u["text"]]
    if not hits:
        raise KeyError((mid, sub))
    return hits[:1]


def ev(spec):
    ids = []
    for kind, mid, key in spec:
        ids += ref(mid, key) if kind == "ref" else find(mid, key)
    return sorted(set(ids))


R = lambda m, k: ("ref", m, k)
F = lambda m, s: ("find", m, s)

# (id, 시리즈, 질문한 회의, 유형, 질문, 정답 요약, 근거 spec)
Q = [
 # ---- 회의 안에서 답이 있는 질문 (in_meeting) ----
 ("Q01", "A", "A6", "in_meeting", "베타 피드백은 어떻게 받기로 했지?", "주 1회 설문으로 받기로 했어요", [R("A6", "D17")]),
 ("Q02", "A", "A6", "in_meeting", "베타는 몇 곳이랑 얼마나 하기로 했어?", "크루 5곳을 초대해서 2주간 해요", [R("A6", "D16")]),
 ("Q03", "A", "A6", "in_meeting", "수동 확인 버튼 구현은 끝났어?", "끝났어요. 내부 테스트에서도 잘 돼요 (준호)", [F("A6", "수동 확인 버튼은 구현 끝났어요")]),
 ("Q04", "A", "A6", "in_meeting", "가입 이탈 지표는 어떻게 정의했어?", "가입 시작 대비 완료 비율로 보기로 했어요 (서연)", [R("A6", "T22")]),
 ("Q05", "A", "A6", "in_meeting", "설문 문항은 누가 언제까지 쓰기로 했어?", "민지, 11월 13일까지", [R("A6", "T24")]),
 ("Q06", "A", "A6", "in_meeting", "스토어 등록 준비는 누가 언제까지야?", "서연, 11월 20일까지", [R("A6", "T28")]),
 ("Q07", "A", "A5", "in_meeting", "첫 화면 시안은 A안이랑 B안 중 뭐로 가기로 했어?", "B안으로 가기로 했어요", [R("A5", "D15")]),
 ("Q08", "A", "A5", "in_meeting", "공지 푸시는 몇 시에 보내기로 했어?", "모임 알림 외 공지 푸시는 오전 8시와 오후 6시에 보내요", [R("A5", "D14")]),
 ("Q09", "A", "A4", "in_meeting", "컬러 토큰 정리는 누가 해? 기한은?", "민지가 하기로 했고, 기한은 정해지지 않았어요", [R("A4", "T14")]),
 ("Q10", "A", "A4", "in_meeting", "크루 공개 범위 기본값은 뭐로 정했어?", "공개로 정했고, 운영자가 바꿀 수 있어요", [R("A4", "D11")]),
 ("Q11", "A", "A3", "in_meeting", "지도는 뭘 쓰기로 했어?", "네이버 지도 SDK를 써요", [R("A3", "D08")]),
 ("Q12", "A", "A3", "in_meeting", "출석 인증 반경은 얼마로 정했어?", "100미터로 정했어요", [R("A3", "D09")]),
 ("Q13", "A", "A2", "in_meeting", "로그인은 어떻게 하기로 했어?", "카카오 로그인만 지원해요. 이메일은 나중에 반응 보고 검토해요", [R("A2", "D04")]),
 ("Q14", "A", "A2", "in_meeting", "크루 정원 기본값은 몇 명이야?", "20명이고, 나중에 늘릴 수 있어요", [R("A2", "D06")]),
 ("Q15", "A", "A1", "in_meeting", "MVP에 뭐 넣기로 했지?", "크루 만들기, 모임 일정, 출석 체크 세 가지예요", [R("A1", "D02")]),

 # ---- 지난 회의록에서 답이 있는 질문 (past_minutes) ----
 ("Q16", "A", "A6", "past_minutes", "첫 화면에 회원가입을 두기로 한 건 언제 정했지?", "10월 23일 회의에서 정했어요", [R("A4", "D10")]),
 ("Q17", "A", "A6", "past_minutes", "크루 정원 기본값이 몇 명이었지?", "20명이에요 (10월 9일 결정)", [R("A2", "D06")]),
 ("Q18", "A", "A6", "past_minutes", "지도 SDK는 뭘 쓰기로 했었지?", "네이버 지도 SDK예요 (10월 16일 결정)", [R("A3", "D08")]),
 ("Q19", "A", "A6", "past_minutes", "카카오 말고 다른 로그인도 지원하기로 했었어?", "아니요, 카카오만 지원해요. 이메일은 나중에 검토하기로만 했어요 (10월 9일)", [R("A2", "D04"), R("A2", "X01")]),
 ("Q20", "A", "A5", "past_minutes", "푸시 알림은 모임 몇 번 보내기로 했었지?", "모임 하루 전과 1시간 전, 두 번이에요 (10월 16일)", [R("A3", "D07")]),
 ("Q21", "A", "A5", "past_minutes", "타깃 사용자가 누구였더라?", "퇴근 후 러닝하는 직장인이에요 (10월 2일)", [R("A1", "D01")]),
 ("Q22", "A", "A5", "past_minutes", "MVP에서 뒤로 미룬 기능이 뭐였지?", "랭킹, 기록 연동, 채팅이에요 (10월 2일)", [R("A1", "D02")]),
 ("Q23", "A", "A4", "past_minutes", "출석은 어떻게 인증하기로 했지?", "위치 기반으로 자동 인증해요 (10월 9일)", [R("A2", "D05")]),
 ("Q24", "A", "A4", "past_minutes", "출석 반경 조사는 어떻게 됐어?", "조사가 끝났고 반경은 100미터로 정했어요 (10월 16일)", [R("A3", "T06"), R("A3", "D09")]),
 ("Q25", "A", "A4", "past_minutes", "웹은 언제 만들기로 했지?", "웹은 이후로 미뤘고, 모바일 앱을 먼저 만들어요 (10월 2일)", [R("A1", "D03")]),
 ("Q26", "A", "A3", "past_minutes", "크루 인터뷰 질문지는 누가 만들었어?", "민지가 초안을 만들었어요 (10월 9일)", [R("A2", "T04")]),
 ("Q27", "A", "A6", "past_minutes", "푸시 발송 주기 후보는 몇 안이었지?", "세 안이에요. 주 1회, 주 2회, 이벤트 있을 때만 (10월 23일)", [F("A4", "세 안 정도로 나왔어요")]),
 ("Q28", "A", "A5", "past_minutes", "컬러는 어떻게 관리하기로 했어?", "토큰으로 관리해요 (10월 23일)", [R("A4", "D12")]),
 ("Q29", "A", "A6", "past_minutes", "크루 공개 범위 기본값은 뭐였지?", "공개예요 (10월 23일)", [R("A4", "D11")]),
 ("Q30", "A", "A6", "past_minutes", "출석 인증 방식이 뭐였더라?", "위치 기반 자동 인증이에요 (10월 9일)", [R("A2", "D05")]),

 # ---- 이번 회의와 지난 회의록을 같이 봐야 하는 질문 (both) ----
 ("Q31", "A", "A6", "both", "베타에서도 출석 반경을 유지한다고 했는데, 원래 얼마였지?", "이번 회의에서 100미터 유지로 정했고, 원래도 100미터였어요 (10월 16일 결정)", [R("A6", "D19"), R("A3", "D09")]),
 ("Q32", "A", "A6", "both", "이번에 첫 화면 가입을 생략하자고 한 건 이전 결정이랑 달라?", "달라 보여요. 10월 23일에는 회원가입을 첫 화면에 두기로 했어요", [R("A6", "C02"), R("A4", "D10")]),
 ("Q33", "A", "A6", "both", "푸시를 주 2회로 줄이기로 한 건 이전 알림 결정이랑 어떻게 연결돼?", "모임 알림은 하루 전·1시간 전으로 정해져 있어요. 이번에 줄이는 푸시가 모임 알림까지 포함하는지는 회의에서 말하지 않았어요", [R("A6", "D18"), R("A3", "D07")]),
 ("Q34", "A", "A6", "both", "가입 이탈 지표는 처음엔 담당이 없었다고 했는데 어떻게 됐어?", "10월 23일에 담당 없이 올라왔고, 10월 30일에 서연이 맡아서 이번 회의에서 끝났어요", [R("A6", "T22"), R("A4", "T17"), R("A5", "T22")]),
 ("Q35", "A", "A5", "both", "첫 화면 B안으로 정했는데, 첫 화면에서 앞서 정한 게 뭐였지?", "10월 23일에 회원가입을 첫 화면에 두기로 했어요. 이번에는 시안을 B안으로 정했어요", [R("A5", "D15"), R("A4", "D10")]),

 # ---- 어디에도 답이 없는 질문 (none) ----
 ("Q36", "A", "A6", "none", "베타에 참여한 크루에게 보상을 주기로 했었나?", "회의에서 나오지 않았어요", []),
 ("Q37", "A", "A5", "none", "iOS 최소 지원 버전은 몇이야?", "회의에서 나오지 않았어요", []),
 ("Q38", "A", "A4", "none", "서버는 어느 클라우드를 쓰기로 했어?", "회의에서 나오지 않았어요", []),
 ("Q39", "A", "A6", "none", "개인정보 처리방침은 누가 쓰기로 했지?", "회의에서 나오지 않았어요", []),
 ("Q40", "A", "A3", "none", "앱 가격 정책은 어떻게 정했어?", "회의에서 나오지 않았어요", []),

 # ---- 시리즈 B (일반화 확인용) ----
 ("Q41", "B", "B3", "in_meeting", "신입 회원은 언제 받기로 했어?", "분기마다 모집해요", [R("B3", "DB06")]),
 ("Q42", "B", "B3", "in_meeting", "후기 우수자에게는 뭘 주기로 했어?", "책을 증정해요", [R("B3", "DB07")]),
 ("Q43", "B", "B4", "in_meeting", "모집 정원은 몇 명이야?", "12명이에요", [R("B4", "DB09")]),
 ("Q44", "B", "B4", "past_minutes", "회비는 얼마로 정했었지?", "월 5천 원이에요 (10월 5일)", [R("B1", "DB02")]),
 ("Q45", "B", "B4", "past_minutes", "모임은 언제 하기로 했었지?", "격주 토요일 오후 2시였어요 (10월 5일). 11월 2일에 매주로 늘리자는 얘기가 나왔어요", [R("B1", "DB01"), R("B3", "C03")]),
 ("Q46", "B", "B3", "past_minutes", "첫 책은 뭐로 정했지?", "에세이예요 (10월 19일)", [R("B2", "DB04")]),
 ("Q47", "B", "B3", "past_minutes", "모임 후기는 어디에 올리기로 했지?", "단톡방에 올려요 (10월 19일)", [R("B2", "DB05")]),
 ("Q48", "B", "B3", "both", "이번에 모임을 매주로 늘리자는 건 이전 결정이랑 달라?", "달라 보여요. 10월 5일에는 격주 토요일 오후 2시로 정했어요", [R("B3", "C03"), R("B1", "DB01")]),
 ("Q49", "B", "B4", "none", "책 구입 예산 상한은 얼마로 정했어?", "회의에서 나오지 않았어요", []),
 ("Q50", "B", "B3", "none", "신입 면접은 어떻게 하기로 했어?", "회의에서 나오지 않았어요", []),
]

questions = []
for qid, series, asked_in, typ, q, ans, spec in Q:
    last = SCRIPTS[asked_in][-1]["id"]
    questions.append({
        "id": qid, "series": series, "asked_in": asked_in, "asked_after": last,
        "type": typ, "question": q, "gold_answer": ans,
        "gold_evidence": ev(spec),
        "expect": {
            "meeting_box": typ in ("in_meeting", "both"),
            "past_minutes_box": typ in ("past_minutes", "both"),
            "not_found": typ == "none",
        },
    })

meta = {
    "status": "draft_unconfirmed", "confirmed_by": None, "confirmed_at": None,
    "note": "전부 가상 데이터. gold_evidence는 대본 발언 번호. 지난 회의록 범위는 같은 시리즈에서 질문한 회의보다 앞선 회의",
    "counts": {t: sum(1 for x in questions if x["type"] == t) for t in ("in_meeting", "past_minutes", "both", "none")},
    "questions": questions,
}
with open(os.path.join(OUT, "questions.json"), "w", encoding="utf-8") as f:
    json.dump(meta, f, ensure_ascii=False, indent=2)
print(len(questions), meta["counts"])
