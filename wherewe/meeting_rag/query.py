"""질문에서 검색 조건을 규칙으로 뽑는다. LLM 을 부르지 않는다.

뽑는 것 (일반적인 것만. 평가 질문에 맞춘 낱말은 넣지 않는다)
  회의 순서   "첫 회의", "두 번째 회의", "지난 회의"
  날짜       "10월 16일" (뒤에 "까지"가 붙으면 할 일 기한, 아니면 회의 날짜)
  사람       질문에 나온 참석자 이름 (이름 목록은 색인에서 가져온다)
  종류       할 일을 묻는가 / 이유를 묻는가 / 지금 상태(바뀌었나, 됐나)를 묻는가 / 여러 개를 묻는가
  빈칸       (v3) 담당이나 기한이 안 정해진 할 일을 묻는가 ("담당자 없이 남은 일", "기한 미정인 일")
"""
import re
from dataclasses import dataclass, field

_ORDINAL = [
    (re.compile(r"(첫|처음|첫\s*번째)\s*회의"), 1),
    (re.compile(r"두\s*번째\s*회의"), 2),
    (re.compile(r"세\s*번째\s*회의"), 3),
    (re.compile(r"(지난|마지막|최근)\s*회의"), -1),
]
_DATE = re.compile(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일(\s*까지)?")
_TODO = re.compile(r"할\s*일|하는\s*일|맡|담당|해야|야\s*하|기한|마감|누가|누구")
_REASON = re.compile(r"왜|이유")
_STATUS = re.compile(r"됐어|되었|정해졌|잡혔|끝났|결국|바꿨|바뀌|바뀐|아직|지금|어떻게\s*됐")
_ALL = re.compile(r"전부|모두|다\s*알려|뭐뭐|목록")
_NO_OWNER = re.compile(r"(담당|맡은\s*사람)\s*(자\s*)?(이\s*|가\s*)?(없|미정|안\s*정|못\s*정)")
_NO_DUE = re.compile(r"(기한|마감|날짜)\s*(이\s*|가\s*)?(없|미정|안\s*정|못\s*정)")


@dataclass
class Parsed:
    meeting_ordinal: int | None = None       # 1 부터. -1 은 마지막 회의
    month_day: tuple | None = None
    date_is_due: bool = False
    people: list = field(default_factory=list)
    want_todo: bool = False
    want_reason: bool = False
    want_status: bool = False
    want_all: bool = False
    want_no_owner: bool = False
    want_no_due: bool = False

    @property
    def has_filter(self):
        return (self.meeting_ordinal is not None or self.month_day is not None or bool(self.people)
                or self.want_no_owner or self.want_no_due)


def parse(question: str, people=()) -> Parsed:
    p = Parsed()
    for rx, n in _ORDINAL:
        if rx.search(question):
            p.meeting_ordinal = n
            break
    m = _DATE.search(question)
    if m:
        p.month_day, p.date_is_due = (int(m[1]), int(m[2])), bool(m[3])
    p.people = [n for n in sorted(set(people), key=len, reverse=True) if n and n in question]
    p.want_todo = bool(_TODO.search(question))
    p.want_reason = bool(_REASON.search(question))
    p.want_status = bool(_STATUS.search(question))
    p.want_all = bool(_ALL.search(question))
    p.want_no_owner = bool(_NO_OWNER.search(question))
    p.want_no_due = bool(_NO_DUE.search(question))
    if p.want_no_owner or p.want_no_due:
        p.want_todo = True
    return p
