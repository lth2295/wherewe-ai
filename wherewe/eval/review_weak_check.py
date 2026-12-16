"""② 미결 안건의 '합의가 약해 보여요' (docs/REVIEW_UNDECIDED.md). 모델 호출 없음 (0원).

  python -m wherewe.eval.review_weak_check     → wherewe/eval/results/review_weak_check.json

개발 DB 모든 회의의 마지막 보드와 가상 평가 보드(inputs/review_server/boards)에 고치기 전·뒤 규칙(agent2.weak_items)을 대어
weak 항목을 센다. 개발 DB 회의는 저장된 확인 목록의 weak 수도 같이 적는다(고치기 전 규칙과 같아야 한다).
"""
import glob
import json
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "wherewe/eval/results/review_weak_check.json"
BOARDS = ROOT / "wherewe/eval/inputs/review_server/boards"


def count(board):
    from wherewe.agents.agent2 import weak_items
    before, after = weak_items(board, fixes=False), weak_items(board, fixes=True)
    return before, after


def main():
    import psycopg
    rows = []
    with psycopg.connect(os.environ["RAG_DATABASE_URL"]) as conn:
        saved = dict(conn.execute("SELECT meeting_id, count(*) FROM wherewe_review_items WHERE kind = 'weak' GROUP BY 1").fetchall())
        has_review = {r[0] for r in conn.execute("SELECT DISTINCT meeting_id FROM wherewe_review_items")}
        for mid, title, payload in conn.execute("SELECT b.meeting_id, m.title, b.payload FROM wherewe_boards b JOIN wherewe_meetings m "
                                                "ON m.id = b.meeting_id WHERE b.kind = 'agenda_board' ORDER BY b.meeting_id"):
            b, a = count(payload)
            rows.append({"where": "dev_db", "meeting": mid, "title": title, "hasReview": mid in has_review, "savedWeak": saved.get(mid, 0),
                         "before": len(b), "after": len(a), "kept": [(x["why"], x["target"]) for x in a],
                         "dropped": [x["target"] for x in b if x["target"] not in {y["target"] for y in a}]})
    for f in sorted(glob.glob(str(BOARDS / "*.json"))):
        if f.endswith(".status.json"):
            continue
        b, a = count(json.load(open(f, encoding="utf-8")))
        rows.append({"where": "synthetic", "meeting": pathlib.Path(f).stem, "before": len(b), "after": len(a),
                     "kept": [(x["why"], x["target"]) for x in a], "dropped": [x["target"] for x in b if x["target"] not in {y["target"] for y in a}]})
    dev = [r for r in rows if r["where"] == "dev_db"]
    dev_rv = [r for r in dev if r["hasReview"]]
    syn = [r for r in rows if r["where"] == "synthetic"]
    summary = {"devMeetings": len(dev), "devWithReview": len(dev_rv),
               "devSavedWeak": sum(r["savedWeak"] for r in dev_rv),
               "devBefore": sum(r["before"] for r in dev_rv), "devAfter": sum(r["after"] for r in dev_rv),
               "devBoardsBefore": sum(r["before"] for r in dev), "devBoardsAfter": sum(r["after"] for r in dev),
               "synthBefore": sum(r["before"] for r in syn), "synthAfter": sum(r["after"] for r in syn)}
    OUT.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    for r in rows:
        if r["before"] or r["after"]:
            print(r["where"], r["meeting"], r["before"], "→", r["after"], r["kept"] and [k[0] for k in r["kept"]])
    print("→", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
