"""운영 지표: 기능별 호출·토큰·비용·걸린 시간·실패 (로드맵 3-1 P2, docs/OPS_METRICS.md). 모델을 부르지 않는다 (0원).

자료
  1) 진짜 모델 E2E 세 번 (results/e2e_real, e2e_real_2, e2e_real_3): 개발 DB 의 실행 기록·도구 호출 시각, cost.json, log.txt
  2) 평가 회의 12개 (C1~E4, 376줄): 팀 서버 재생 기록(inputs/review_server/boards/*.status.json), ① 다시 돌린 기록(a1_recheck)

실행
  python -m wherewe.eval.ops_metrics --snapshot    # 개발 DB 를 읽어 results/ops_metrics/e2e_runs.json 에 저장 (RAG_DATABASE_URL)
  python -m wherewe.eval.ops_metrics               # 저장해 둔 것으로 표만 (DB 없이)
"""
import argparse
import json
import os
import pathlib
import re
import statistics as st

ROOT = pathlib.Path(__file__).resolve().parents[2]
RES = ROOT / "wherewe/eval/results"
OUT = RES / "ops_metrics"
INP = ROOT / "wherewe/eval/inputs/review_server"
SYN = ROOT / "wherewe/data/synthetic"
RUNS = ["e2e_real", "e2e_real_2", "e2e_real_3"]
CDE = "C1 C2 C3 C4 D1 D2 D3 D4 E1 E2 E3 E4".split()
P_IN, P_OUT = 0.10 / 1e6, 0.50 / 1e6


def usd(i, o):
    return (i or 0) * P_IN + (o or 0) * P_OUT


def snapshot():
    import psycopg
    ids = {r: json.load(open(RES / r / "ids.json")) for r in RUNS}
    mids = {v: r for r, d in ids.items() for k, v in d.items() if k.startswith("m")}
    rows = []
    with psycopg.connect(os.environ["RAG_DATABASE_URL"]) as c:
        cur = c.cursor()
        cur.execute("SELECT id, meeting_id, kind, status, stop_reason, llm_calls, tool_calls, input_tokens, output_tokens, "
                    "extract(epoch FROM finished_at - started_at)::float FROM wherewe_agent_runs WHERE meeting_id = ANY(%s) ORDER BY id",
                    (list(mids),))
        for rid, m, kind, status, stop, calls, tools, tin, tout, secs in cur.fetchall():
            cur2 = c.cursor()
            cur2.execute("SELECT c.tool, extract(epoch FROM c.created_at - lag(c.created_at, 1, r.started_at) OVER (ORDER BY c.step))::float "
                         "FROM wherewe_tool_calls c JOIN wherewe_agent_runs r ON r.id = c.run_id WHERE c.run_id = %s ORDER BY c.step", (rid,))
            rows.append({"run": mids[m], "runId": rid, "meeting": m, "kind": kind, "status": status, "stopReason": stop,
                         "llmCalls": calls, "toolCalls": tools, "inputTokens": tin, "outputTokens": tout, "seconds": secs,
                         "steps": [{"tool": t, "secondsSincePrev": s} for t, s in cur2.fetchall()]})
    OUT.mkdir(parents=True, exist_ok=True)
    json.dump({"source": "개발 DB wherewe_agent_runs·wherewe_tool_calls (읽기만)",
               "note": "① 실행(assistant_*)의 seconds 는 이 실행들 당시 코드에서 판단 뒤 기록 시각이라 실제 걸린 시간이 아니다 (7907e90 에서 고침)",
               "rows": rows}, open(OUT / "e2e_runs.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"저장: {OUT / 'e2e_runs.json'} ({len(rows)}개 실행)")


def med_max(v):
    v = [x for x in v if x is not None]
    return f"{st.median(v):.1f} / {max(v):.1f}" if v else "-"


def report():
    snap = json.load(open(OUT / "e2e_runs.json"))["rows"]
    print("## 1. 진짜 모델 E2E 세 번 (회의 6개, 발언 99줄)\n")
    print("| 어디 | 회의 6개 합 호출 | 입력 / 출력 토큰 | $ | 회의 하나당 $ |\n|---|---|---|---|---|")
    team = {"calls": 0, "in": 0, "out": 0}
    for r in RUNS:
        t = json.load(open(RES / r / "cost.json"))["team_server"]["total"]
        team["calls"] += t["calls"]; team["in"] += t["input"]; team["out"] += t["output"]
    tu = usd(team["in"], team["out"])
    print(f"| 팀 서버 (분류·안건 상태·요약·의견·할 일·회의 요약) | {team['calls']} | {team['in']:,} / {team['out']:,} | {tu:.4f} | {tu / 6:.4f} |")
    total = tu
    names = {"assistant_fixed": "① 회의 중 도우미", "review": "② 마무리 확인", "answer": "질문 답변 (질문 12개)"}
    for k in ["assistant_fixed", "review", "answer"]:
        rs = [x for x in snap if x["kind"] == k]
        i, o = sum(x["inputTokens"] or 0 for x in rs), sum(x["outputTokens"] or 0 for x in rs)
        u = usd(i, o); total += u
        print(f"| {names[k]} | {sum(x['llmCalls'] for x in rs)} | {i:,} / {o:,} | {u:.4f} | {u / 6:.4f} |")
    print(f"| 합계 | | | {total:.4f} | {total / 6:.4f} |\n")

    print("| 걸린 시간 (초, 중간값 / 최대) | 실행 수 | 전체 | 모델 부르기 전 단계 | 실패 |\n|---|---|---|---|---|")
    for k in ["answer", "review", "assistant_fixed"]:
        rs = [x for x in snap if x["kind"] == k]
        pre = [sum(s["secondsSincePrev"] for s in x["steps"] if s["tool"] in ("get_board", "get_utterances", "search_past_minutes")) for x in rs]
        secs = "기록 없음 (판단 뒤 기록, 고침 7907e90)" if k == "assistant_fixed" else med_max([x["seconds"] for x in rs])
        print(f"| {names[k]} | {len(rs)} | {secs} | {med_max(pre) if k != 'assistant_fixed' else '-'} | {sum(x['status'] != 'done' for x in rs)} |")
    search = [s["secondsSincePrev"] for x in snap if x["kind"] == "answer" for s in x["steps"] if s["tool"] == "search_past_minutes"]
    llm_rev = [s["secondsSincePrev"] for x in snap if x["kind"] == "review" and x["llmCalls"] for s in x["steps"] if s["tool"] == "verify_citation"]
    print(f"\n- 질문 답변의 지난 회의록 검색: {', '.join(f'{x:.2f}' for x in sorted(search))}초")
    print(f"- ② 가 모델을 부른 실행의 판단 단계: {', '.join(f'{x:.2f}' for x in sorted(llm_rev))}초. 모델을 안 부른 실행(앞 회의 없음)은 0.02초 이하")
    waits = []
    for r in RUNS:
        waits += [int(x) for x in re.findall(r"회의록 작성 화면까지 (\d+)초", open(RES / r / "log.txt", encoding="utf-8").read())]
    print(f"- [회의 마무리] → 회의록 작성 화면: {waits} 초 (실행 순서대로 회의 1·2, 3·4, 5·6)\n")

    print("## 2. 평가 회의 12개 (C1~E4, 발언 376줄)\n")
    lines = sum(sum(1 for l in open(SYN / f"{m}.script.jsonl", encoding="utf-8") if '"speaker"' in l) for m in CDE)
    tc = ti = to = terr = 0
    for m in CDE:
        s = json.load(open(INP / f"boards/{m}.status.json"))
        tc += s["usage"]["calls"]; ti += s["usage"]["input_tokens"]; to += s["usage"]["output_tokens"]; terr += s.get("errors", 0)
    print("| 어디 | 호출 | 입력 / 출력 토큰 | $ | 발언 100줄당 $ | 모델 오류 |\n|---|---|---|---|---|---|")
    print(f"| 팀 서버 재생 (회의 12개) | {tc} | {ti:,} / {to:,} | {usd(ti, to):.4f} | {usd(ti, to) / lines * 100:.4f} | {terr} |")
    for k in range(3):
        c = i = o = e = 0
        for m in CDE:
            d = json.load(open(INP / f"a1_recheck/{m}.s{k}.json"))
            c += d["llmCalls"]; i += d["usage"]["input_tokens"]; o += d["usage"]["output_tokens"]; e += d["modelErrors"]
        print(f"| ① 고정 방식 + 새 발언 읽기 (표본 {k}) | {c} | {i:,} / {o:,} | {usd(i, o):.4f} | {usd(i, o) / lines * 100:.4f} | {e} |")
    print(f"\n- 발언 {lines}줄, 회의당 평균 {lines / len(CDE):.0f}줄")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", action="store_true")
    a = ap.parse_args()
    if a.snapshot:
        snapshot()
    report()
