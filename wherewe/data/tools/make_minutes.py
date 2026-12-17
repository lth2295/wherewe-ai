"""가상 회의 라벨 -> 팀 RAG가 받는 확정 회의록(formatVersion 1.0).

규칙 (EVAL_CRITERIA의 규칙과 같다)
- 결정 사항: 라벨의 결정만. 약한 합의(W01)와 철회된 발언(C01)은 넣지 않는다
- 할 일: 담당·기한이 비어 있으면 AI가 채우지 않고 "담당 미정", "기한 미정"으로 둔다
- 미완료 안건: 아직 안 끝난 일(담당·기한이 비었거나 '이어서'인 일)
- 줄마다 원본 항목 번호(D01, T03 등)를 옆 파일(.map.json)에 적는다. 검색 평가에서 정답 조각을 찾는 데 쓴다
"""
import json, os
from pathlib import Path

D = Path(__file__).resolve().parent.parent / "synthetic"
OUT = D / "minutes"
OUT.mkdir(exist_ok=True)

IDS = {"A1": 101, "A2": 102, "A3": 103, "A4": 104, "A5": 105, "A6": 106,
       "B1": 201, "B2": 202, "B3": 203, "B4": 204,
       "C1": 301, "C2": 302, "C3": 303, "C4": 304,       # C: 검색 평가 v3 최종용 (v3 규칙을 고정한 뒤 만듦)
       "D1": 401, "D2": 402, "D3": 403, "D4": 404,       # D: 검색 평가 v4 최종용 (v4 규칙을 고정한 뒤 만듦)
       "E1": 501, "E2": 502, "E3": 503, "E4": 504,       # E: 검색 평가 v5 최종용 (v5 규칙을 고정한 뒤 만듦)
       "F1": 601, "F2": 602, "F3": 603, "F4": 604,      # F: v6·① 다시 재기 최종용 (docs/SERIES_F_EVAL.md 를 고정한 뒤 만듦)
       "G1": 701, "G2": 702, "G3": 703, "G4": 704,      # G: 지금 코드로 ①·② 다시 재기 (docs/SERIES_G_EVAL.md 를 고정한 뒤 만듦)
       "H1": 801, "H2": 802, "H3": 803, "H4": 804}       # H: #80·#82 뒤 ①·② 다시 재기 (docs/SERIES_H_EVAL.md 를 고정한 뒤 만듦)
HOUR = {"A": "11:00:00", "B": "19:00:00", "C": "20:00:00", "D": "15:00:00", "E": "09:00:00", "F": "10:00:00", "G": "19:00:00", "H": "20:00:00"}
# 라벨에 '충돌' 후보로 올라와 있지만 회의에서는 합의된 결정 후보 (is_conflict_candidate)는 결정 사항에 넣는다.


def next_day(date: str) -> str:
    import datetime as dt
    return (dt.date.fromisoformat(date) + dt.timedelta(days=1)).isoformat()


def task_line(t):
    owner = t["owner"] or "담당 미정"
    due = t["due"] or "기한 미정"
    return f'{t["text"]} ({owner}, {due})'


TASK_TEXT = {}
for _p in D.glob("*.labels.json"):
    for _t in json.loads(_p.read_text(encoding="utf-8"))["action_items"]:
        TASK_TEXT[_t["id"]] = _t["text"]


def open_items(label):
    """담당·기한이 비었거나 이어서 하기로 한 일"""
    items = []
    for t in label["action_items"]:
        if t["owner"] is None or t["due"] is None:
            miss = [n for n, v in (("담당", t["owner"]), ("기한", t["due"])) if v is None]
            items.append((t["id"], f'{t["text"]}: {", ".join(miss)} 미정'))
    for c in label.get("carry_in", []):
        if "ongoing" in c["resolution"]:
            items.append((c["item"], f'{TASK_TEXT[c["item"]]}: 이어서 진행 중'))
    return items


def build(mid):
    label = json.loads((D / f"{mid}.labels.json").read_text(encoding="utf-8"))
    meta = label["meeting"]
    sections, mapping = [], {}

    sections.append({"title": "회의 개요", "content": f'- 주제: {meta["topic"].split(" (")[0]}\n- 일시: {meta["date"]}'})
    mapping["회의 개요"] = []

    dec = label["decisions"]
    sections.append({"title": "결정 사항", "content": "\n".join(f'- {d["text"]}' for d in dec) or "해당 내용 없음"})
    mapping["결정 사항"] = [d["id"] for d in dec]

    acts = label["action_items"]
    sections.append({"title": "할 일", "content": "\n".join(f"- {task_line(t)}" for t in acts) or "해당 내용 없음"})
    mapping["할 일"] = [t["id"] for t in acts]

    oi = open_items(label)
    sections.append({"title": "미완료 안건", "content": "\n".join(f"- {s}" for _, s in oi) or "해당 내용 없음"})
    mapping["미완료 안건"] = [i for i, _ in oi]

    doc = {
        "formatVersion": "1.0",
        "meetingId": IDS[mid],
        "meetingStartAt": f'{meta["date"]}T{HOUR[mid[0]]}',
        "confirmedAt": f'{next_day(meta["date"])}T09:00:00',
        "sections": sections,
    }
    (OUT / f"{mid}.minutes.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / f"{mid}.minutes.map.json").write_text(json.dumps({"meetingId": IDS[mid], "lines": mapping}, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    for m in IDS:
        build(m)
    print(len(IDS), "개 회의록 생성 ->", OUT)
