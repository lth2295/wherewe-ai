"""시리즈 G: 지금 코드로 ①·② 를 처음 보는 회의에서 다시 재기 (docs/SERIES_G_EVAL.md).

  python -m wherewe.eval.series_g ingest     # G 확정 회의록을 팀 RAG(시험 DB)에 넣는다 (임베딩만, 0원)
  python -m wherewe.eval.series_g collect    # 재생 보드·① 결과를 ② 입력 자리로 옮긴다 (0원)
  python -m wherewe.eval.series_g report     # 결과 모으기 → wherewe/eval/results/series_g/summary.json (0원)

순서 (실행 명령은 SERIES_G_EVAL.md 4절):
  1) ingest  2) python wherewe/replay/replay_meeting.py G1..G4 --provider openai
  3) python -m wherewe.agents.run_agent1 G1..G4 --mode fixed --scan --past --provider openai --tag s0|s1|s2
  4) collect  5) python -m wherewe.eval.review_server_2 g --samples 0 1 2 --modes S1-late  6) report
"""
import json
import pathlib
import shutil
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
SYN = ROOT / "wherewe/data/synthetic"
MEETINGS = ["G1", "G2", "G3", "G4"]
INPUTS = ROOT / "wherewe/eval/inputs/review_server"
OUT = ROOT / "wherewe/eval/results/series_g"


def ingest():
    from rag.chunking import split_pieces
    from rag.config import CHUNK_TOKENS
    from rag.loaders.minutes import load_minutes
    from wherewe.team_api import connect, embedder, store_minutes
    conn, emb = connect(), embedder(threads=2)
    with conn.cursor() as cur:
        cur.execute("SELECT doc_id FROM rag_documents WHERE workspace_id = 1 AND source_type = 'minutes' AND embed_model = %s", (emb.model_id,))
        have = {r[0] for r in cur.fetchall()}
    for m in MEETINGS:
        mins = json.loads((SYN / "minutes" / f"{m}.minutes.json").read_text(encoding="utf-8"))
        if mins["meetingId"] in have:
            print(m, "이미 있음")
            continue
        chunks = split_pieces(load_minutes(mins).pieces, emb.passage_tokens, min(CHUNK_TOKENS, emb.max_tokens))
        n = store_minutes(conn, mins["meetingId"], "1", 1, f"{m} 회의록", chunks, emb.embed_passages([c.embed_text for c in chunks]), emb.model_id)
        print(m, "넣음 조각", n)


def collect():
    (INPUTS / "a1_g").mkdir(parents=True, exist_ok=True)
    for m in MEETINGS:
        shutil.copy(ROOT / f"out/replay/{m}/final_board.json", INPUTS / f"boards/{m}.json")
        st = ROOT / f"out/replay/{m}/status.json"
        if st.exists():
            shutil.copy(st, INPUTS / f"boards/{m}.status.json")
        for s in range(3):
            src = ROOT / f"out/agent1/{m}/fixed_past_scan_s{s}.json"
            if src.exists():
                shutil.copy(src, INPUTS / f"a1_g/{m}.s{s}.json")
    print("옮김:", sorted(p.name for p in (INPUTS / "a1_g").glob("*.json")))


def report():
    from wherewe.agents.run_agent1 import seq
    out = {"a1": [], "a1Cost": 0.0, "replay": {}, "review": None}
    for m in MEETINGS:
        st = INPUTS / f"boards/{m}.status.json"
        if st.exists():
            out["replay"][m] = json.loads(st.read_text())
    for s in range(3):
        row = {"sample": s, "expected": 0, "found": 0, "silent": 0, "extra": 0, "alerts": 0, "replyOwnerMissing": 0, "attitudeAlerts": 0, "byItem": {}}
        for m in MEETINGS:
            p = INPUTS / f"a1_g/{m}.s{s}.json"
            if not p.exists():
                continue
            r = json.loads(p.read_text())
            lab = json.loads((SYN / f"{m}.labels.json").read_text(encoding="utf-8"))
            sc = r["score"]
            row["expected"] += len(sc["expected"])
            row["found"] += sum(e["alerted"] for e in sc["expected"])
            row["silent"] += len(sc["silentViolations"])
            row["extra"] += len(sc["extra"])
            row["alerts"] += len(r["alerts"])
            out["a1Cost"] += r["usage"]["costUSD"]
            for e in sc["expected"]:
                row["byItem"][e["item"]] = e["alerted"]
            for ro in lab.get("reply_owner", []):         # G3: 답한 사람이 담당인 할 일에 "담당 없음" 을 낸 알림
                ev = {seq(u) for u in ro["utterances"]}
                row["replyOwnerMissing"] += sum(1 for a in r["alerts"] if a["kind"] == "missing_owner_or_due"
                                                and set(a["evidenceSeqs"]) & ev and "owner" in (a.get("missing") or []))
            att = {seq(u) for n in lab["non_items"] if n.get("attitude") for u in n["utterances"]}
            row["attitudeAlerts"] += sum(1 for a in r["alerts"] if set(a["evidenceSeqs"]) & att)    # G4: 태도 표현에 낸 알림
        out["a1"].append(row)
    rv = ROOT / "wherewe/eval/results/review_server_2/g_s012_S1-late.json"
    if rv.exists():
        out["review"] = json.loads(rv.read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for row in out["a1"]:
        print(f"① 표본 {row['sample']}: 정답 알림 {row['found']}/{row['expected']}, 알리면 안 되는 것 {row['silent']}, 정답 밖 {row['extra']}, "
              f"알림 {row['alerts']}, 답한 사람에 담당 없음 {row['replyOwnerMissing']}, 태도 표현 알림 {row['attitudeAlerts']}")
    print(f"① 비용 \\${out['a1Cost']:.4f} → {OUT.relative_to(ROOT)}/summary.json")


if __name__ == "__main__":
    {"ingest": ingest, "collect": collect, "report": report}[sys.argv[1]]()
