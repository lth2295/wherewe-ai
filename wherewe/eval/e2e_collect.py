"""진짜 모델 E2E 실행 결과 모으기 (docs/E2E_REAL.md 13절부터). 모델을 부르지 않는다 (0원).

  python -m wherewe.eval.e2e_collect e2e_real_8 --metrics <팀 서버 /metrics 를 저장한 파일>

- results/<실행>/ids.json 의 회의 번호로 DB(RAG_DATABASE_URL)를 읽어 같은 폴더에 쓴다.
  answers.json   질문마다 답 칸·notes·지난 회의록 검색 결과(via·indexed·llmCalls)·check_answer 원문
  alerts.json    회의별 ① 알림
  decisions.json ① 판단 기록 (모델 답 원문 포함)
  gap_todos.json 보드 밖 할 일 찾기
  cost.json      팀 서버(/metrics, 새로 띄운 서버라 0에서 시작) + WhereWe(실행 기록), 걸린 시간
  timing.json    (12-15) 알림이 회의 끝 알림보다 몇 초 먼저 생겼나, ① 새 발언 읽기 창이 마지막 줄이 들어온 뒤 몇 초에 읽혔나
                 (회의 시작 = wherewe_meetings.created_at, 줄 시각 = start_ms 라 몇 초 어긋날 수 있다. docs/LIVE_SCAN_WAIT.md)
- 7차까지는 같은 모양을 손으로 모았다. 이 스크립트는 그 모양을 따른다.
"""
import argparse
import json
import os
import pathlib
import re
from collections import defaultdict

ROOT = pathlib.Path(__file__).resolve().parents[2]
RES = ROOT / "wherewe/eval/results"
P_IN, P_OUT = 0.10 / 1e6, 0.50 / 1e6


def usd(i, o):
    return round((i or 0) * P_IN + (o or 0) * P_OUT, 5)


def team_metrics(path):
    """Prometheus 글에서 gen_ai_client_token_usage 의 작업별 호출 수·토큰."""
    by = defaultdict(lambda: {"calls": 0, "input": 0, "output": 0})
    pat = re.compile(r'^gen_ai_client_token_usage_(count|sum)\{([^}]*)\}\s+([0-9.e+]+)')
    for line in pathlib.Path(path).read_text().splitlines():
        m = pat.match(line)
        if not m:
            continue
        labels = dict(re.findall(r'(\w+)="([^"]*)"', m.group(2)))
        task, typ, v = labels.get("ai_task", "?"), labels.get("gen_ai_token_type"), float(m.group(3))
        if m.group(1) == "count" and typ == "input":
            by[task]["calls"] += int(v)
        elif m.group(1) == "sum" and typ in ("input", "output"):
            by[task][typ] += int(v)
    tot = {k: sum(x[k] for x in by.values()) for k in ("calls", "input", "output")}
    tot["usd"] = usd(tot["input"], tot["output"])
    return {"by_task": dict(by), "total": tot, "source": "새로 띄운 서버 /metrics (0에서 시작)"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run", help="results 아래 실행 폴더 (ids.json 이 있어야 함)")
    ap.add_argument("--metrics", help="팀 서버 /metrics 를 저장한 파일")
    a = ap.parse_args()
    out = pathlib.Path(a.run) if os.sep in a.run else RES / a.run   # 경로를 주면 그 폴더 (리허설)
    ids = json.loads((out / "ids.json").read_text())
    mids = [ids[k] for k in sorted(ids, key=lambda k: int(k[1:]) if k[1:].isdigit() else 0) if k.startswith("m") and k[1:].isdigit()]
    import psycopg
    from psycopg.rows import dict_row
    with psycopg.connect(os.environ["RAG_DATABASE_URL"], row_factory=dict_row) as c:
        q = lambda sql, *p: c.execute(sql, p).fetchall()
        runs = q("SELECT id, kind, meeting_id, status, llm_calls, input_tokens, output_tokens, stop_reason, error, "
                 "extract(epoch FROM finished_at - started_at)::float AS sec FROM wherewe_agent_runs "
                 "WHERE meeting_id = ANY(%s) ORDER BY id", mids)
        tools = defaultdict(list)
        for t in q("SELECT run_id, step, tool, input, result, error FROM wherewe_tool_calls WHERE run_id = ANY(%s) ORDER BY run_id, step",
                   [r["id"] for r in runs]):
            tools[t["run_id"]].append(t)

        answers = []
        for a_ in q("SELECT id, meeting_id, run_id, question, status, meeting_box, past_box, general_box, notes, error_code "
                    "FROM wherewe_answers WHERE meeting_id = ANY(%s) ORDER BY id", mids):
            ts = tools.get(a_["run_id"], [])
            answers.append({
                "run": a_["run_id"], "meeting": a_["meeting_id"], "question": a_["question"], "status": a_["status"],
                "meeting_box": a_["meeting_box"], "past_box": a_["past_box"], "general_box": a_["general_box"], "notes": a_["notes"],
                "error": a_["error_code"],
                "search": [{"input": t["input"], "result": t["result"], "error": t["error"]} for t in ts if t["tool"] == "search_past_minutes"],
                "check_answer": next(({k: t["result"].get(k) for k in ("raw", "kept", "dropped")} for t in ts if t["tool"] == "check_answer"), None),
            })

        alerts = {str(m): [{"id": r["id"], "runId": r["run_id"], "kind": r["kind"], "text": r["text"], "evidenceSeqs": r["evidence_seqs"],
                            "reason": r["reason"], "itemId": r["item_id"], "pastRef": r["past_ref"], "missing": r["missing"],
                            "atSeq": r["at_seq"], "createdAt": str(r["created_at"])}
                           for r in q("SELECT * FROM wherewe_alerts WHERE meeting_id = %s ORDER BY id", m)] for m in mids}

        decisions = [{"meeting": r["meeting_id"], "run": r["run_id"], "itemKey": r["item_key"], "itemType": r["item_type"],
                      "itemText": r["item_text"], "decision": r["decision"], "reason": r["reason"], "atSeq": r["at_seq"],
                      "final": r["final"], "modelError": r["model_error"], "raw": r["raw"]}
                     for r in q("SELECT * FROM wherewe_assistant_decisions WHERE meeting_id = ANY(%s) ORDER BY id", mids)]

        timing = {}
        for m in mids:
            created, ended = q("SELECT created_at, ended_at FROM wherewe_meetings WHERE id = %s", m)[0].values()
            start_ms = {r["seq"]: r["start_ms"] for r in q("SELECT seq, start_ms FROM wherewe_utterances WHERE meeting_id = %s", m)}
            last = max(start_ms) if start_ms else 0
            end_run = q("SELECT min(r.started_at) AS t FROM wherewe_agent_runs r JOIN wherewe_tool_calls t ON t.run_id = r.id "
                        "WHERE r.meeting_id = %s AND t.tool = 'end_of_meeting'", m)[0]["t"]
            wins = []
            for d in q("SELECT d.item_key, d.decision, r.started_at FROM wherewe_assistant_decisions d JOIN wherewe_agent_runs r ON r.id = d.run_id "
                       "WHERE d.meeting_id = %s AND d.item_type = 'scan' ORDER BY d.id", m):
                first = int(d["item_key"].split("@")[1])
                ls = min(first + 5, last)
                arrived = created.timestamp() + (start_ms.get(ls) or 0) / 1000
                wins.append({"window": f"{first}-{ls}", "decision": d["decision"], "readAfterLastLineS": round(d["started_at"].timestamp() - arrived, 1),
                             "atFinish": bool(end_run and d["started_at"] >= end_run)})
            al = [{"itemId": r["item_id"], "kind": r["kind"], "beforeEndS": round(ended.timestamp() - r["created_at"].timestamp(), 1) if ended else None}
                  for r in q("SELECT item_id, kind, created_at FROM wherewe_alerts WHERE meeting_id = %s ORDER BY id", m)]
            timing[str(m)] = {"endedAt": str(ended), "scanWindows": wins, "alerts": al}

        gap = {}
        for r in runs:
            if r["kind"] != "gap_todos":
                continue
            s = next((t["result"] for t in tools.get(r["id"], []) if t["tool"] == "save_gap_todos"), None) or {}
            gap[f"meeting_{r['meeting_id']}"] = {"run": r["id"], "status": r["status"], "raw": s.get("raw"),
                                                 "todos": s.get("todos"), "dropped": s.get("dropped")}

    by_kind = defaultdict(lambda: {"runs": 0, "calls": 0, "input": 0, "output": 0, "status": defaultdict(int)})
    for r in runs:
        k = by_kind[r["kind"]]
        k["runs"] += 1
        k["calls"] += r["llm_calls"] or 0
        k["input"] += r["input_tokens"] or 0
        k["output"] += r["output_tokens"] or 0
        k["status"][r["status"]] += 1
    rag = {"calls": 0, "input": 0, "output": 0}                 # 답변 실행 안에서 회의 RAG(색인·질문 읽기)가 쓴 몫
    for a_ in answers:
        for s in a_["search"]:
            res = s["result"] or {}
            rag["calls"] += res.get("llmCalls", 0)
            rag["input"] += res.get("inputTokens", 0)
            rag["output"] += res.get("outputTokens", 0)
    rag["usd"] = usd(rag["input"], rag["output"])
    ww = {k: sum(x[k] for x in by_kind.values()) for k in ("calls", "input", "output")}
    ww["usd"] = usd(ww["input"], ww["output"])
    cost = {"model": "gpt-6-luna", "price_per_1M": {"input": 0.1, "output": 0.5}}
    if a.metrics:
        cost["team_server"] = team_metrics(a.metrics)
    cost["wherewe"] = {"by_kind": {k: {**v, "status": dict(v["status"])} for k, v in by_kind.items()}, "total": ww,
                       "meeting_rag_inside_answer": rag, "source": f"DB wherewe_agent_runs, 회의 {'·'.join(map(str, mids))}"}
    if a.metrics:
        t = cost["team_server"]["total"]
        cost["all"] = {"calls": t["calls"] + ww["calls"], "usd": round(t["usd"] + ww["usd"], 5)}
    cost["run_seconds"] = {k: [{"meeting": r["meeting_id"], "calls": r["llm_calls"], "sec": round(r["sec"] or 0, 2)}
                               for r in runs if r["kind"] == k] for k in by_kind}

    for name, obj in (("answers", answers), ("alerts", alerts), ("decisions", decisions), ("gap_todos", gap), ("cost", cost), ("timing", timing)):
        (out / f"{name}.json").write_text(json.dumps(obj, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"answers": len(answers), "alerts": {k: len(v) for k, v in alerts.items()}, "decisions": len(decisions),
                      "gap": {k: len(v["todos"] or []) for k, v in gap.items()}, "cost": cost.get("all"), "wherewe": ww,
                      "meeting_rag": rag}, ensure_ascii=False))


if __name__ == "__main__":
    main()
