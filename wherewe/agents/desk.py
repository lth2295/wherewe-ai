"""회의 비서가 쓰는 도구 (docs/ASSISTANT_AGENT.md 5절). 읽기는 기록에서 하고, 바꾸기는 변경 묶음(changes)에만 쌓는다. 저장은 사람이 승인한 뒤 서버가 한다.

records 는 아래를 가진 객체 (서버: api/secretary.py 의 DbRecords, 평가: 메모리)
  meetings            [{"id", "title", "series", "date"(ISO), "status", "agendas":[글], "decisions":[글], "todos":[{"itemId","text","owner","due"}], "open":[글]}]
                      status: 예정 | 진행 중 | 기록 없음 | 초안 | 확정
  talk(meeting_id)    [{"seq", "text"}]
  open_items(series)  회의 준비 조사 결과 {"items": [...], "meetings": [...], "left"} (agents/prep_agent.py)
"""
import copy
import json
import re
from datetime import date

MAX_CHANGES, MAX_AGENDAS, MAX_LINES = 20, 20, 20
PLANNED, DRAFT, CONFIRMED = "예정", "초안", "확정"
CLOSED = ("끝남", "바뀜")
READ = ("list_meetings", "get_meeting", "search", "read_lines", "open_items")
WRITE = ("create_meeting", "add_agenda", "edit_todo", "add_todo", "cancel_change")
_META = re.compile(r"\s+")


def from_doc(doc):
    """화면의 회의록 MinutesSection[] → 결정·할 일·미완료 안건. 할 일 줄을 고르는 규칙은 store.minutes_todos 와 같다."""
    out = {"decisions": [], "todos": [], "open": []}
    for sec in doc or []:
        title = sec.get("title") or ""
        for it in sec.get("items") or []:
            text = (it.get("text") or "").strip()
            if not text:
                continue
            if "할 일" in title or it.get("isTodo"):
                out["todos"].append({"itemId": it.get("id"), "text": text, "owner": (it.get("owner") or "").strip() or None, "due": (it.get("due") or "").strip() or None})
            elif "결정" in title:
                out["decisions"].append(text)
            elif "미완료" in title:
                out["open"].append(text)
    return out


def grams(text):
    return {w[i:i + 2] for w in re.findall(r"[0-9A-Za-z가-힣]+", text) for i in range(max(1, len(w) - 1))}


def _clean(v, limit=200):
    return _META.sub(" ", v).strip()[:limit] if isinstance(v, str) else ""


class Desk:
    def __init__(self, records, request, today: date):
        self.records, self.today = records, today
        self.m = {str(x["id"]): {**copy.deepcopy(x), "id": str(x["id"])} for x in records.meetings}
        for x in self.m.values():
            x["todos"] = [{**t, "id": f"t{i}"} for i, t in enumerate(x["todos"], 1)]
        self.series = list(dict.fromkeys(x["series"] for x in self.m.values() if x["series"]))
        self.changes, self._n, self._new = [], 0, 0
        self.seen = request                          # 부탁과 이번에 읽은 글. 담당 이름은 여기 있는 것만 쓸 수 있다

    def call(self, name, args, allow=READ + WRITE):
        """도구 하나를 부른다. (결과, None) 또는 (None, 돌려보내는 까닭)"""
        if name not in allow or not isinstance(args, dict):
            return None, f"쓸 수 없는 도구예요: {name}"
        try:
            res = getattr(self, name)(**args)
        except ValueError as e:
            return None, str(e)
        except TypeError:
            return None, "인자 이름이나 개수가 맞지 않아요"
        if name in READ:
            self.seen += "\n" + json.dumps(res, ensure_ascii=False)
        return res, None

    # ---- 확인 ----
    def _get(self, mid):
        x = self.m.get(re.sub(r"\s*번?\s*(회의)?$", "", str(mid).strip()))      # 우리가 "24번 회의"라고 보여 주므로 그대로 써도 받는다
        if x is None:
            raise ValueError(f"'{mid}' 회의가 없어요. list_meetings 로 번호를 확인하세요")
        return x

    def _series(self, name):
        if name not in self.series:
            raise ValueError(f"{name} 이라는 모임이 없어요. 모임: {', '.join(self.series)}")
        return name

    @staticmethod
    def _date(v):
        try:
            return date.fromisoformat(v).isoformat()
        except (TypeError, ValueError):
            raise ValueError("날짜는 YYYY-MM-DD 로 써야 해요")

    def _owner(self, v):
        v = _clean(v, 50)
        if v and v not in self.seen:
            raise ValueError(f"{v} 은(는) 부탁이나 읽은 기록에 없는 이름이에요. 담당을 지어내지 마세요")
        return v or None

    def _add(self, change):
        if len(self.changes) >= MAX_CHANGES:
            raise ValueError(f"한 번에 {MAX_CHANGES}개까지만 바꿀 수 있어요")
        self._n += 1
        self.changes.append({"id": f"c{self._n}", **change})
        return self.changes[-1]

    # ---- 읽기 ----
    def list_meetings(self, series=None):
        rows = [x for x in self.m.values() if not series or str(series) in (x["series"] or "")]
        return [f"{x['id']} | {x['series'] or '모임 없음'} | {x['date']} | {x['status']} | {x['title']}" for x in rows] or [f"그런 모임이 없어요. 모임: {', '.join(self.series)}"]

    def get_meeting(self, meeting):
        x = self._get(meeting)
        out = {k: x[k] for k in ("id", "title", "series", "date", "status", "agendas", "decisions", "open") if x[k]}
        if x["todos"]:
            out["todos"] = [{k: t[k] for k in ("id", "text", "owner", "due")} for t in x["todos"]]
        return out

    def search(self, query):
        q, rows = grams(_clean(query)), []
        if not q:
            raise ValueError("query 가 비어 있어요")
        for x in self.m.values():
            lines = [("안건", t) for t in x["agendas"]] + [("결정", t) for t in x["decisions"]] + [("미완료 안건", t) for t in x["open"]]
            lines += [(f"할 일 {t['id']}", f"{t['text']} (담당 {t['owner'] or '없음'}, 기한 {t['due'] or '없음'})") for t in x["todos"]]
            if not x["id"].startswith("new"):
                lines += [(f"발언 {u['seq']}줄", u["text"]) for u in self.records.talk(x["id"])]
            rows += [(len(q & grams(t)) / len(q), x["date"] or "", f"{x['id']}번 회의({x['series'] or '모임 없음'}, {x['date']}, {x['status']}) {kind}: {t}") for kind, t in lines]
        rows.sort(key=lambda r: r[:2], reverse=True)
        return [t for s, _, t in rows[:10] if s > 0.2] or ["찾은 것이 없어요. 다른 말로 찾아보세요"]

    def read_lines(self, meeting, **span):
        x = self._get(meeting)
        try:
            lo, hi = int(span["from"]), int(span["to"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("from 과 to 는 줄 번호여야 해요")
        lo, hi = max(1, min(lo, hi)), max(lo, hi)
        return [f"{u['seq']}. {u['text']}" for u in self.records.talk(x["id"]) if lo <= u["seq"] <= min(hi, lo + MAX_LINES - 1)] or ["그런 줄이 없어요"]

    def open_items(self, series):
        """지난 할 일·미룬 주제의 지금 상태 + 아직 확정 안 한 회의록의 할 일·미완료 안건. 끝난 것은 이름만 준다 (안건에 넣지 않게)."""
        self._series(series)
        try:
            got = self.records.open_items(series)
        except Exception:
            raise ValueError("지난 일 조사가 실패했어요. get_meeting 과 search 로 직접 확인하세요")
        mid = {m["n"]: str(m["id"]) for m in got["meetings"]}
        keep, closed = [], []
        for r in got["items"]:
            name = r["text"].split(" — ", 1)[0]
            if r["status"] in CLOSED:
                closed.append(name)
                continue
            todo = r["kind"] == "todo"
            keep.append({"kind": "할 일" if todo else "미룬 주제", "text": name, "status": r["status"], "from": mid.get(r["meeting"]),
                         **({"owner": r["owner"], "due": r["due"]} if todo else {}), **({"note": r["reason"]} if r["reason"] else {})})
        for x in self.m.values():                    # 초안의 할 일은 아직 조사 대상이 아니라 회의록에 적힌 그대로 준다
            if x["series"] == series and x["status"] == DRAFT:
                keep += [{"kind": "할 일", "text": t["text"], "status": "처음 확인", "from": x["id"], "todo": t["id"], "owner": t["owner"], "due": t["due"]} for t in x["todos"]]
                known = " ".join([k["text"] for k in keep] + closed)       # 이름이 이미 나온 것(담당 미정·이어서 진행 중)은 다시 적지 않는다
                keep += [{"kind": "미완료 안건", "text": o, "status": "처음 확인", "from": x["id"]} for o in x["open"] if o.split(":", 1)[0].strip() not in known]
        return {"open": keep, "closed": closed, **({"notChecked": got["left"]} if got.get("left") else {})}

    # ---- 바꾸기 (제안) ----
    def create_meeting(self, title, date, agendas, series=None):
        title, day = _clean(title), self._date(date)
        if not title:
            raise ValueError("title 이 비어 있어요")
        if day < self.today.isoformat():
            raise ValueError(f"{day} 은(는) 이미 지난 날이에요. 오늘은 {self.today.isoformat()} 이에요")
        if series:
            self._series(series)
            same = next((x for x in self.m.values() if x["series"] == series and x["date"] == day), None)
            if same:
                raise ValueError(f"{series} 모임의 {day} 회의는 이미 있어요 ({same['id']}번, {same['status']}). 예정된 회의면 add_agenda 로 안건을 넣으세요")
        names = list(dict.fromkeys(a for a in map(_clean, agendas if isinstance(agendas, list) else []) if a))
        if not names or len(names) > MAX_AGENDAS:
            raise ValueError(f"agendas 는 안건 이름 1~{MAX_AGENDAS}개의 목록이어야 해요")
        c = self._add({"do": "create_meeting", "title": title, "series": series or None, "date": day, "agendas": names})
        self._new += 1
        mid = c["meeting"] = f"new{self._new}"
        self.m[mid] = {"id": mid, "title": title, "series": series or "", "date": day, "status": PLANNED, "agendas": names, "decisions": [], "todos": [], "open": []}
        return {"change": c["id"], "meeting": mid}

    def add_agenda(self, meeting, title):
        x, title = self._get(meeting), _clean(title)
        if x["status"] != PLANNED:
            raise ValueError(f"{x['id']}번 회의는 {x['status']} 상태라 안건을 넣을 수 없어요. 예정된 회의에만 넣을 수 있어요")
        if not title:
            raise ValueError("title 이 비어 있어요")
        if title in x["agendas"]:
            raise ValueError("이미 있는 안건이에요")
        if len(x["agendas"]) >= MAX_AGENDAS:
            raise ValueError(f"안건은 {MAX_AGENDAS}개까지예요")
        if x["id"].startswith("new"):                # 방금 만든 회의: 만들기 제안의 안건 목록(같은 목록)에 더한다
            x["agendas"].append(title)
            return {"change": next(c["id"] for c in self.changes if c.get("meeting") == x["id"]), "agendas": x["agendas"]}
        c = self._add({"do": "add_agenda", "meeting": x["id"], "title": title})
        x["agendas"].append(title)
        return {"change": c["id"], "agendas": x["agendas"]}

    def _draft(self, meeting):
        x = self._get(meeting)
        if x["status"] != DRAFT:
            raise ValueError(f"{x['id']}번 회의는 {x['status']} 상태라 회의록을 고칠 수 없어요. 초안만 고칠 수 있어요")
        return x

    def edit_todo(self, meeting, todo, owner=None, due=None):
        x = self._draft(meeting)
        t = next((t for t in x["todos"] if t["id"] == todo), None) or next((t for t in x["todos"] if t["text"] == _clean(todo)), None)
        if t is None:
            raise ValueError(f"{x['id']}번 회의록에 {todo} 할 일이 없어요. get_meeting 으로 할 일 번호를 확인하세요")
        new = {k: v for k, v in (("owner", self._owner(owner)), ("due", self._date(due) if due else None)) if v and v != t[k]}
        if not new:
            raise ValueError("바꿀 owner 나 due 가 없거나 지금 값과 같아요")
        if not t.get("itemId"):
            raise ValueError("방금 더한 할 일이에요. cancel_change 로 빼고 add_todo 로 다시 넣으세요")
        c = next((c for c in self.changes if c["do"] == "edit_todo" and (c["meeting"], c["itemId"]) == (x["id"], t["itemId"])), None)
        if c is None:
            c = self._add({"do": "edit_todo", "meeting": x["id"], "todo": t["id"], "itemId": t["itemId"], "text": t["text"], "before": {"owner": t["owner"], "due": t["due"]}})
        c.update(new)
        t.update(new)
        return {"change": c["id"], "todo": {k: t[k] for k in ("id", "text", "owner", "due")}}

    def add_todo(self, meeting, text, owner=None, due=None):
        x, text = self._draft(meeting), _clean(text, 500)
        if not text:
            raise ValueError("text 가 비어 있어요")
        if any(t["text"] == text for t in x["todos"]):
            raise ValueError("이미 있는 할 일이에요. 담당·기한은 edit_todo 로 고치세요")
        row = {"text": text, "owner": self._owner(owner), "due": self._date(due) if due else None}
        c = self._add({"do": "add_todo", "meeting": x["id"], **row})
        x["todos"].append({"id": f"t{len(x['todos']) + 1}", "itemId": None, "change": c["id"], **row})
        return {"change": c["id"]}

    def cancel_change(self, change):
        c = next((c for c in self.changes if c["id"] == change), None)
        if c is None:
            raise ValueError(f"{change} 라는 제안이 없어요. 지금 제안: {', '.join(c['id'] for c in self.changes) or '없음'}")
        self.changes.remove(c)
        if c["do"] == "create_meeting":
            del self.m[c["meeting"]]
        elif c["do"] == "add_agenda":
            self.m[c["meeting"]]["agendas"].remove(c["title"])
        elif c["do"] == "edit_todo":
            next(t for t in self.m[c["meeting"]]["todos"] if t["itemId"] == c["itemId"]).update(c["before"])
        else:
            x = self.m[c["meeting"]]
            x["todos"] = [t for t in x["todos"] if t.get("change") != c["id"]]
        return {"canceled": c["id"]}
