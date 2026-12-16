"""보드보다 먼저 읽은 창의 알림을 ② 가 마지막 보드로 다시 맞추기 (docs/SCAN_BEFORE_BOARD.md). 모델 호출 없음 (0원).

  python -m wherewe.eval.scan_board_check     → wherewe/eval/results/scan_board_check.json

개발 DB 의 모든 회의에서 서버가 ② 에 넘기는 ① 기록(store.assistant_record)과 마지막 보드로 agent2.late_board_item 을 대어 본다.
"""
import json
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "wherewe/eval/results/scan_board_check.json"


def main():
    from wherewe.agents.agent2 import late_board_item
    from wherewe.api import store
    from wherewe.db.db import connect
    rows, n_alerts = [], 0
    with connect(os.environ["RAG_DATABASE_URL"]) as conn:
        mids = [r[0] for r in conn.execute("SELECT id FROM wherewe_meetings ORDER BY id")]
        for mid in mids:
            rec = store.assistant_record(conn, mid)["a1"]
            b = store.get_board(conn, mid, "agenda_board")
            if not rec or not b:
                continue
            todos = [t for a in b["payload"].get("agendas", []) for t in a.get("todos", [])]
            for al in rec["alerts"]:
                n_alerts += 1
                got = late_board_item(al, todos)
                if got is False:
                    continue
                rows.append({"meeting": mid, "itemId": al["itemId"], "missing": al["missing"], "before": {"target": al["text"], "why": "①이 회의 중 알림: " + al["reason"]},
                             "after": None if got is None else {"target": got["target"], "why": got["why"]}})
    summary = {"alerts": n_alerts, "changed": len(rows), "dropped": sum(r["after"] is None for r in rows),
               "targetChanged": sum(1 for r in rows if r["after"] and r["after"]["target"] != r["before"]["target"])}
    OUT.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    for r in rows:
        print(r["meeting"], r["itemId"], r["missing"], "|", r["before"]["why"][:70], "\n   →", r["after"] and (r["after"]["target"][:60], r["after"]["why"][:140]))
    print("→", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
