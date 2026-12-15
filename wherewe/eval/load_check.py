"""여러 회의를 동시에 돌릴 때 (docs/LOAD_CHECK.md). 모델 요금 0원.

  python -m wherewe.eval.load_check --meetings 1,3,6 --delay 3      → wherewe/eval/results/load_check.json

- 서버(wherewe.api.app)를 이 프로세스 안에서 띄운다(시험 DB, 팀 서버 echo). WhereWe 의 모델(①·②·질문·할 일 찾기)은
  team_api.make_llm 을 바꿔 끼워 '호출마다 delay 초 쉬고 시험용 가짜 답을 주는 모델'로 돈다. 운영 코드는 그대로다.
- 회의 하나 = 가상 회의 A1 의 앞 LINES 줄을 gap 초 간격으로 발언 저장 + 팀 서버 줄 묶음(5줄마다), 중간에 질문 하나, 끝 알림.
- 잰 것: 질문 답 시간, 발언 저장 응답 시간, ① 새 발언 읽기 창이 마지막 줄이 들어온 뒤 읽히기까지, 회의 끝 → ② 끝, 실패.
"""
import argparse
import json
import os
import pathlib
import statistics as st
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "wherewe/eval/results/load_check.json"
SYN = ROOT / "wherewe/data/synthetic"
LINES = 24
ASK_AT = 12


class SlowFake:
    """호출마다 delay 초 쉬고 시험용 가짜 모델의 답을 준다 (실제 모델 한 번이 2~6초, OPS_METRICS.md)."""

    def __init__(self, delay):
        from shared.llm import make_llm
        self.fake, _ = make_llm({"X_PROVIDER": "fake"}, "X")
        self.delay, self.model = delay, "slow-fake"

    def generate(self, system, user, timeout_s):
        time.sleep(self.delay)
        return self.fake.generate(system, user, timeout_s)


def setup(delay, port):
    for k in ("OPENAI_API_KEY",):
        os.environ.pop(k, None)
    os.environ.update({"RAG_DATABASE_URL": os.environ["RAG_TEST_DATABASE_URL"], "HF_HUB_OFFLINE": "1", "LLM_PROVIDER": "echo",
                       "RAG_LLM_PROVIDER": "fake", "WHEREWE_ASK": "real", "WHEREWE_REVIEW": "real", "WHEREWE_ASSISTANT": "real",
                       "WHEREWE_GAP_TODOS": "real", "BACKEND_BASE_URL": f"http://127.0.0.1:{port}"})
    import wherewe.team_api as ta
    ta.make_llm = lambda env=None, **kw: (SlowFake(delay), 30.0)
    import uvicorn
    from wherewe.api.app import app
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    import httpx
    for _ in range(120):
        try:
            if httpx.get(f"http://127.0.0.1:{port}/wherewe/meetings", timeout=2).status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.5)
    raise SystemExit("서버가 안 뜸")


def one_meeting(base, tag, gap, out):
    import httpx
    ag = json.load(open(SYN / "agendas/A1.agendas.json", encoding="utf-8"))
    rows = [json.loads(l) for l in open(SYN / "A1.script.jsonl", encoding="utf-8")][:LINES]
    rec = {"tag": tag, "postMs": [], "arrived": {}, "errors": []}
    with httpx.Client(timeout=120) as cl:
        def call(method, path, **kw):
            t = time.time()
            r = cl.request(method, base + path, **kw)
            if r.status_code >= 400:
                rec["errors"].append(f"{method} {path} {r.status_code}")
            return r, time.time() - t
        r, _ = call("POST", "/wherewe/meetings", json={"title": f"부하 {tag}", "series": f"부하 {tag}"})
        mid = r.json()["id"]
        rec["meeting"] = mid
        call("POST", f"/internal/meetings/{mid}/events", json={"meetingId": mid, "event": "start", "atMs": 0, "wall": "2026-12-15T19:00:00.000+09:00"})
        call("PUT", f"/internal/meetings/{mid}/agendas", json={"meetingId": mid, "version": 1, "attendees": ag["attendees"], "agendas": ag["agendas"]})
        batch, n = [], 0
        asker = None
        for i, row in enumerate(rows, 1):
            ms = int(i * gap * 1000)                               # 서버는 정수 ms 만 받는다
            ln = {"seq": i, "startMs": ms, "endMs": ms + 1500, "text": f"{row['speaker']}: {row['text']}"}
            _, dt = call("POST", f"/wherewe/meetings/{mid}/utterances", json={"lines": [ln]})
            rec["postMs"].append(round(dt * 1000, 1))
            rec["arrived"][i] = time.time()
            batch.append({**ln, "kind": None, "lowConfidence": False, "recovered": False, "manual": False})
            if len(batch) == 5:
                n += 1
                call("POST", f"/internal/meetings/{mid}/batches", json={"meetingId": mid, "batch": n, "lines": batch, "edits": []})
                batch = []
            if i == ASK_AT:
                def ask():
                    with httpx.Client(timeout=120) as c2:
                        t = time.time()
                        r = c2.post(base + "/wherewe/ask", json={"question": "지금까지 정한 게 뭐야?", "meetingId": mid})
                        rec["askS"] = round(time.time() - t, 2)
                        if r.status_code >= 400:
                            rec["errors"].append(f"ask {r.status_code}")
                asker = threading.Thread(target=ask)
                asker.start()
            time.sleep(gap)
        if batch:
            n += 1
            call("POST", f"/internal/meetings/{mid}/batches", json={"meetingId": mid, "batch": n, "lines": batch, "edits": []})
        t_end = time.time()
        call("POST", f"/internal/meetings/{mid}/events", json={"meetingId": mid, "event": "end", "atMs": int((LINES + 1) * gap * 1000), "wall": "2026-12-15T19:30:00.000+09:00"})
        for _ in range(900):
            runs = cl.get(f"{base}/wherewe/meetings/{mid}/runs").json().get("runs", [])
            rv = [x for x in runs if x["kind"] == "review" and x.get("status") in ("done", "failed")]
            if rv:
                rec["endToReviewS"] = round(time.time() - t_end, 1)
                rec["failedRuns"] = [x["kind"] for x in runs if x.get("status") == "failed"]
                break
            time.sleep(0.5)
        if asker:
            asker.join()
    out.append(rec)


def scan_lags(recs):
    """① 새 발언 읽기 창마다: 창 마지막 줄이 들어온 때 → 그 창을 판단한 실행이 시작한 때 (회의 중 실행만)."""
    import psycopg
    lags, at_end = [], 0
    with psycopg.connect(os.environ["RAG_DATABASE_URL"]) as c:
        for rec in recs:
            mid = rec["meeting"]
            end_run = c.execute("SELECT min(r.started_at) FROM wherewe_agent_runs r JOIN wherewe_tool_calls t ON t.run_id = r.id "
                                "WHERE r.meeting_id = %s AND t.tool = 'end_of_meeting'", (mid,)).fetchone()[0]
            for key, started in c.execute("SELECT d.item_key, r.started_at FROM wherewe_assistant_decisions d JOIN wherewe_agent_runs r "
                                          "ON r.id = d.run_id WHERE d.meeting_id = %s AND d.item_type = 'scan'", (mid,)):
                last = min(int(key.split("@")[1]) + 5, LINES)
                if end_run and started >= end_run:
                    at_end += 1
                    continue
                lags.append(started.timestamp() - rec["arrived"][last])
    return lags, at_end


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--meetings", default="1,3,6")
    ap.add_argument("--delay", type=float, default=3.0)
    ap.add_argument("--gap", type=float, default=2.0)
    ap.add_argument("--port", type=int, default=8003)
    a = ap.parse_args()
    from wherewe.db.db import connect
    from wherewe.db.migrate import migrate
    with connect(os.environ["RAG_TEST_DATABASE_URL"]) as c:
        migrate(c)
    setup(a.delay, a.port)
    base = f"http://127.0.0.1:{a.port}"
    result = {"delayS": a.delay, "gapS": a.gap, "lines": LINES, "runs": []}
    for k, n in enumerate(int(x) for x in a.meetings.split(",")):
        recs, ths = [], []
        for j in range(n):
            th = threading.Thread(target=one_meeting, args=(base, f"{k}-{n}-{j}-{int(time.time())}", a.gap, recs))
            th.start()
            ths.append(th)
            time.sleep(0.3)
        for th in ths:
            th.join()
        lags, at_end = scan_lags(recs)
        posts = sorted(x for r in recs for x in r["postMs"])
        row = {"meetings": n,
               "askS": [r.get("askS") for r in recs],
               "postMsP50": posts[len(posts) // 2], "postMsP95": posts[int(len(posts) * 0.95) - 1],
               "scanLagS": {"n": len(lags), "median": round(st.median(lags), 1) if lags else None, "max": round(max(lags), 1) if lags else None},
               "scanWindowsAtEnd": at_end,
               "endToReviewS": [r.get("endToReviewS") for r in recs],
               "errors": [e for r in recs for e in r["errors"]], "failedRuns": [f for r in recs for f in r.get("failedRuns", [])]}
        result["runs"].append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("→", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
