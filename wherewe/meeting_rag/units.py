"""확정 회의록과 발언을 색인 단위로 바꾼다. DB·모델 없이 돈다.

단위
  decision  회의록 "결정 사항" 한 줄
  todo      회의록 "할 일" 한 줄. 같은 일이 "미완료 안건"에도 있으면 is_open 으로 합친다
  talk      발언 한 줄. 맞장구("네", "좋아요")처럼 짧은 발언은 넣지 않는다
  topic     (v3) 논의만 하고 정하지 않은 주제 한 건. 색인할 때 LLM 이 뽑는다 (links.MeetingReader, topic_units)

돌려주는 글(text)은 짧게 두고, 임베딩할 글(embed_text)에만 회의 날짜·주제와 앞 발언을 붙인다.
"회의 개요" 섹션은 단위로 만들지 않는다 (주제·날짜는 다른 단위에 붙는다).
"해당 내용 없음"처럼 섹션이 비었다는 표시 줄도 단위로 만들지 않는다 (v2 final 에서 할 일 단위로 들어가 1등을 차지한 버그).
"""
import re
from dataclasses import dataclass, field
from datetime import date

DECISION, TODO, TALK, TOPIC = "decision", "todo", "talk", "topic"
MIN_TALK_CHARS = 7          # 글자·숫자만 셌을 때 이보다 짧은 발언은 맞장구로 보고 뺀다

_TODO = re.compile(r"^(?P<what>.+?)\s*\((?P<owner>[^,()]+),\s*(?P<due>[^()]+)\)\s*$")
_OPEN = re.compile(r"^(?P<what>.+?)\s*:\s*(?P<missing>.+)$")
_TOPIC = re.compile(r"^주제\s*:\s*(.+)$")
_EMPTY = re.compile(r"^(?:해당\s*(?:내용|사항|항목)?\s*없음|(?:내용|사항|항목)?\s*없음|없습니다|n/?a|-+)[.。]?$", re.I)


@dataclass
class Unit:
    kind: str
    text: str
    embed_text: str
    owner: str | None = None
    due: date | None = None
    is_open: bool = False
    speaker: str | None = None
    source: dict = field(default_factory=dict)


def kdate(d: date) -> str:
    return f"{d.month}월 {d.day}일"


def _lines(content: str) -> list[str]:
    out = []
    for raw in (content or "").splitlines():
        s = raw.strip()
        if s.startswith(("- ", "* ")):
            s = s[2:].strip()
        if s:
            out.append(s)
    return out


def _value(s: str, missing_words=("미정", "없음")):
    s = s.strip()
    return None if not s or s == "-" or any(w in s for w in missing_words) else s


def _date(s: str | None):
    if not s:
        return None
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s.strip())
    return date(int(m[1]), int(m[2]), int(m[3])) if m else None


def topic_of(minutes: dict) -> str:
    for sec in minutes.get("sections", []):
        for line in _lines(sec.get("content", "")):
            m = _TOPIC.match(line)
            if m:
                return m[1].strip()
    return ""


def _head(day: date, topic: str, with_topic: bool) -> str:
    return (f"{kdate(day)} {topic} 회의" if with_topic else f"{kdate(day)} 회의").replace("  ", " ")


def minutes_units(minutes: dict, day: date, topic: str, todo_meta: bool = True, with_topic: bool = True,
                  todo_topic: bool = True) -> list[Unit]:
    """todo_meta: 할 일 임베딩 글에 "담당 …, 기한 …"을 붙인다.
    with_topic: 임베딩 글 머리말에 회의 주제를 붙인다. 붙이면 주제 낱말이 그 회의의 모든 단위에 들어가서, 질문이 주제 낱말을 쓰면
    그 회의 단위가 통째로 올라온다 (v4 final, "설문 결과 정리는 누가 언제까지"가 주제 "설문 결과와 버디 운영" 회의의 할 일들에 밀려 9위)."""
    head = _head(day, topic, with_topic)
    thead = _head(day, topic, with_topic and todo_topic)   # 할 일 머리말 (todo_topic=False 면 주제를 뺀다)
    units, todos = [], {}
    for sec in minutes.get("sections", []):
        title = sec.get("title", "")
        for i, line in enumerate(_lines(sec.get("content", ""))):
            if _EMPTY.match(line):                      # 줄 번호(i)는 그대로 세야 map.json 과 맞는다
                continue
            if title == "결정 사항":
                units.append(Unit(DECISION, f"[{kdate(day)} 회의] 결정: {line}", f"{head} 결정: {line}",
                                  source={"lines": [[title, i]]}))
            elif title == "할 일":
                m = _TODO.match(line)
                what, owner, due_raw = (m["what"], _value(m["owner"]), m["due"]) if m else (line, None, "")
                due = _date(_value(due_raw) if due_raw else None)
                u = Unit(TODO, "", "", owner=owner, due=due, source={"lines": [[title, i]]})
                u.text = f"[{kdate(day)} 회의] 할 일: {what} (담당 {owner or '미정'}, 기한 {kdate(due) if due else '미정'})"
                u.embed_text = f"{thead} 할 일: {what}" + (f". 담당 {owner or '미정'}, 기한 {kdate(due) if due else '미정'}" if todo_meta else "")
                todos[what.strip()] = u
                units.append(u)
            elif title == "미완료 안건":
                m = _OPEN.match(line)
                u = todos.get(m["what"].strip()) if m else None
                if u:
                    u.is_open = True
                    u.source["lines"].append([title, i])
                    u.text += " · 미완료"
                    u.embed_text += " · 미완료"
                else:                                   # 할 일에 없는 미완료 줄은 그대로 할 일 단위로 둔다
                    units.append(Unit(TODO, f"[{kdate(day)} 회의] 미완료: {line}", f"{thead} 미완료: {line}",
                                      is_open=True, source={"lines": [[title, i]]}))
    return units


def _core_len(text: str) -> int:
    return len(re.sub(r"[^0-9A-Za-z가-힣]", "", text))


CTX_BEFORE, CTX_AFTER = 2, 1   # 발언을 임베딩할 때 붙이는 앞뒤 발언 수 (맞장구는 세지 않는다)


def talk_units(utterances: list[dict], day: date, topic: str, with_topic: bool = True) -> list[Unit]:
    """utterances: [{"id", "speaker", "text"}] 회의 순서대로.
    "그럼 그건 민지님이 한 걸로 해요" 같은 발언은 혼자서는 무엇에 대한 말인지 모른다. 그래서 앞 2줄·뒤 1줄을
    임베딩 글에만 붙인다. source.pos 는 회의 안 순번이라, 검색에서 붙어 있는 발언을 합칠 때 쓴다."""
    head = _head(day, topic, with_topic)
    real = [(i, u) for i, u in enumerate(utterances) if _core_len(u["text"]) >= MIN_TALK_CHARS]
    units = []
    for j, (pos, u) in enumerate(real):
        say = lambda x: f"{x['speaker']}: {x['text']}"
        before = " / ".join(say(x) for _, x in real[max(0, j - CTX_BEFORE):j])
        after = " / ".join(say(x) for _, x in real[j + 1:j + 1 + CTX_AFTER])
        embed = f"{head}. " + (f"{before} / " if before else "") + f"[{say(u)}]" + (f" / {after}" if after else "")
        units.append(Unit(TALK, f"[{kdate(day)} 회의] {say(u)}", embed,
                          speaker=u["speaker"], source={"utterances": [u["id"]], "pos": pos}))
    return units


def topic_units(topics, day: date, topic: str) -> list[Unit]:
    """links.Topic 목록 → 단위. 돌려주는 글은 모델이 쓴 요약이라 "논의(미결)"로 표시하고 발언 번호를 같이 단다."""
    head = f"{kdate(day)} {topic} 회의".replace("  ", " ")
    return [Unit(TOPIC, f"[{kdate(day)} 회의] 논의(미결): {t.title} — {t.summary}",
                 f"{head} 논의만 하고 정하지 않음: {t.title}. {t.summary}", source={"utterances": list(t.utterances)})
            for t in topics]


def meeting_units(minutes: dict | None, utterances: list[dict], day: date, topic: str | None = None,
                  todo_meta: bool = True, embed_topic: str = "all") -> list[Unit]:
    """embed_topic: 임베딩 글 머리말의 회의 주제를 "all" 모든 단위에, "notodo" 할 일만 빼고, "talk" 발언 단위에만, "none" 어디에도 붙이지 않음"""
    topic = topic if topic is not None else (topic_of(minutes) if minutes else "")
    return ((minutes_units(minutes, day, topic, todo_meta, embed_topic in ("all", "notodo"), embed_topic != "notodo") if minutes else [])
            + talk_units(utterances, day, topic, embed_topic != "none"))


def alias_items(units: list[Unit]) -> list[tuple[str, str]]:
    """(v6) 다른 이름을 받을 항목: 회의록의 결정·할 일 단위. [(단위 순번, 항목 글)]"""
    out = []
    for i, u in enumerate(units):
        if u.kind == DECISION and "결정: " in u.text:
            out.append((str(i), u.text.split("결정: ", 1)[1]))
        elif u.kind == TODO:
            body = u.text.split("] ", 1)[1] if "] " in u.text else u.text
            body = re.sub(r"^(할 일|미완료): ", "", body)
            out.append((str(i), re.sub(r"\s*\(담당 .*$", "", body)))
    return out


def add_aliases(units: list[Unit], aliases: dict[str, list[str]]) -> list[Unit]:
    """(v6) 다른 이름을 임베딩 글 끝에만 붙인다. 보이는 글(text)은 그대로다."""
    for key, names in aliases.items():
        u = units[int(key)]
        u.embed_text += f" (다른 말: {', '.join(names)})"
    return units
