"""WhereWe 가상 데이터 검사. 저장소 루트에서 `python -m pytest wherewe/tests -q` 로 돌린다."""
import json
from pathlib import Path

from rag.loaders.minutes import check_format, load_minutes

D = Path(__file__).resolve().parents[1] / "data" / "synthetic"


def _flat(x):
    if isinstance(x, dict):
        return [i for v in x.values() for i in _flat(v)]
    if isinstance(x, list):
        return [i for v in x for i in _flat(v)]
    return [x]


def _ids(mid):
    return {json.loads(l)["id"] for l in (D / f"{mid}.script.jsonl").read_text(encoding="utf-8").splitlines()}


def test_label_evidence_exists_in_scripts():
    for lp in sorted(D.glob("*.labels.json")):
        mid = lp.name.split(".")[0]
        labels = json.loads(lp.read_text(encoding="utf-8"))
        refs = []
        for sec in ("decisions", "action_items"):
            for it in labels[sec]:
                refs += _flat(it["evidence"])
        for sec in ("conflict", "trap", "weak_evidence", "boundary"):
            for it in labels["plants"].get(sec, []):
                refs += _flat(it.get("utterances", []))
        missing = [r for r in refs if isinstance(r, str) and r not in _ids(mid)]
        assert not missing, (mid, missing)


def test_questions_evidence_exists():
    q = json.loads((D / "questions.json").read_text(encoding="utf-8"))["questions"]
    for x in q:
        for m in {e.split("-")[0] for e in x["gold_evidence"]}:
            assert all(e in _ids(m) for e in x["gold_evidence"] if e.startswith(m)), x["id"]
        if x["type"] == "none":
            assert not x["gold_evidence"]


def test_minutes_load_with_team_loader():
    files = sorted((D / "minutes").glob("*.minutes.json"))
    assert len(files) == 34         # A 6 + B 4 + C 4 + D 4 + E 4 + F 4 + G 4 + H 4 (C·D·E: 검색 평가 v3·v4·v5 최종용, F: SERIES_F_EVAL.md, G: SERIES_G_EVAL.md, H: SERIES_H_EVAL.md)
    for p in files:
        doc = json.loads(p.read_text(encoding="utf-8"))
        assert check_format(doc) == "1.0"
        assert load_minutes(doc).pieces, p.name


def test_blanks_are_not_filled():
    """담당·기한이 비어 있는 할 일은 회의록에서도 '미정'이어야 한다 (AI가 채우지 않는다)"""
    for lp in sorted(D.glob("*.labels.json")):
        mid = lp.name.split(".")[0]
        labels = json.loads(lp.read_text(encoding="utf-8"))
        doc = json.loads((D / "minutes" / f"{mid}.minutes.json").read_text(encoding="utf-8"))
        todo = next(s for s in doc["sections"] if s["title"] == "할 일")["content"]
        for t in labels["action_items"]:
            line = next(l for l in todo.splitlines() if l.startswith(f'- {t["text"]} ('))
            assert ("담당 미정" in line) == (t["owner"] is None), (mid, t["id"])
            assert ("기한 미정" in line) == (t["due"] is None), (mid, t["id"])


def test_map_matches_minutes():
    for p in sorted((D / "minutes").glob("*.minutes.map.json")):
        mid = p.name.split(".")[0]
        mp = json.loads(p.read_text(encoding="utf-8"))["lines"]
        doc = json.loads((D / "minutes" / f"{mid}.minutes.json").read_text(encoding="utf-8"))
        for s in doc["sections"]:
            lines = [l for l in s["content"].splitlines() if l.strip() and l != "해당 내용 없음"]
            if s["title"] == "회의 개요":
                continue
            assert len(lines) == len(mp[s["title"]]), (mid, s["title"])
