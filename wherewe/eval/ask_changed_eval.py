"""세 칸 답변이 이번 회의에서 바뀐 결정을 같이 말하는지 (기준: wherewe/docs/ASK_CHANGED_DECISION.md, 먼저 커밋).

  # 1) 입력 고정 (모델 안 부름, 0원). 개발 DB 의 E2E 회의와 평가 회의록 검색을 읽어 파일로 남긴다
  set -a && . ./.env && set +a && export HF_HUB_OFFLINE=1
  python -m wherewe.eval.ask_changed_eval --build
  # 2) 실행. 모델 답은 원문으로 캐시에 남긴다 (다시 돌리면 캐시만 써서 0원)
  python -m wherewe.eval.ask_changed_eval --run --versions v1,v2 --samples 0,1,2,3,4 --set e2e
  python -m wherewe.eval.ask_changed_eval --run --versions v1,v2 --samples 0,1 --set eval   # 1단계가 K1 을 넘었을 때만
  # 3) 표
  python -m wherewe.eval.ask_changed_eval --report

- e2e: 진짜 모델 E2E 에서 "지난 회의에서 장소 어디로 정했었지?" 를 물은 순간의 입력 (회의 6 = 세 번째 실행, 회의 8 = P4).
  보드는 그때 버전이 남지 않아, 마지막 보드에서 근거 줄이 모두 질문 시점(8번 줄) 안인 항목만 남겨 만든다 (어림)
- eval: 처음 세 칸 답변 평가의 질문 50개 (개발 7 + 최종 43, wherewe/data/synthetic/questions.json). 결과를 이미 본 자료라 '참고'
- 표본 n 은 같은 입력을 n 번째로 다시 받은 답이다 (캐시 열쇠에 표본 번호를 넣는다)
"""
import argparse, hashlib, json, os, pathlib, sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "wherewe/data/tools"))
SYN = ROOT / "wherewe/data/synthetic"
INP = ROOT / "wherewe/eval/inputs/ask_changed"
CACHE = ROOT / "wherewe/eval/cache/ask_changed.json"
JCACHE = ROOT / "wherewe/eval/cache/ask_changed_judge.json"
RES = ROOT / "wherewe/eval/results/ask_changed.json"
SPLITS = ["A1", "A2", "A3", "B1", "A4", "A5", "A6", "B2", "B3", "B4"]
E2E = {"m6": 6, "m8": 8}                 # 개발 DB 회의 번호. 질문은 8번 줄 뒤
E2E_Q, E2E_AT = "지난 회의에서 장소 어디로 정했었지?", 8
PRICE_IN, PRICE_OUT = 0.10, 0.50


def build():
    import psycopg
    from psycopg.rows import dict_row
    from wherewe.agents.agent1 import _board_brief
    from wherewe.api import store
    from wherewe.api.real_ai import RagSearch
    INP.mkdir(parents=True, exist_ok=True)
    conn = psycopg.connect(os.environ["RAG_DATABASE_URL"], row_factory=dict_row)
    search = RagSearch()
    cases = []
    for name, m in E2E.items():
        lines = [{"seq": u["seq"], "text": u["text"]} for u in store.utterances(conn, m, limit=100000) if u["seq"] <= E2E_AT]
        b = store.get_board(conn, m, "agenda_board")["payload"]
        cut = {"agendas": [{"decisionPoints": [d for d in a.get("decisionPoints", []) if max(d.get("evidenceSeqs") or [0]) <= E2E_AT],
                            "todos": [t for t in a.get("todos", []) if max(t.get("evidenceSeqs") or [0]) <= E2E_AT]}
                           for a in b.get("agendas", [])]}
        ws = conn.execute("select workspace_id from wherewe_meetings where id=%s", (m,)).fetchone()["workspace_id"]
        hits = search(ws, store.earlier_minutes(conn, m), E2E_Q, 5)
        cases.append({"id": f"e2e-{name}", "question": E2E_Q, "brief": _board_brief(cut), "lines": lines, "hits": hits,
                      "expect": {"meeting_box": True, "past_minutes_box": True, "not_found": False},
                      "meetingMust": "2층 라운지", "meetingSeq": 7, "pastMust": "3층 대회의실"})
    (INP / "e2e.json").write_text(json.dumps(cases, ensure_ascii=False, indent=1), encoding="utf-8")
    # 처음 세 칸 답변 평가와 같은 입력 (run_eval.py 의 질문 부분)
    from wherewe.agents.past_minutes import make_search_fn
    from wherewe.agents.run_agent1 import load_boards
    qs = [q for q in json.load(open(SYN / "questions.json", encoding="utf-8"))["questions"] if q["asked_in"] in SPLITS]
    rows, fns = [], {}
    for q in qs:
        m = q["asked_in"]
        if m not in fns:
            sc = [json.loads(l) for l in open(SYN / f"{m}.script.jsonl", encoding="utf-8") if '"speaker"' in l]
            fns[m] = ([{"seq": i + 1, "text": r["text"]} for i, r in enumerate(sc)], load_boards(m), make_search_fn(m))
        allines, boards, fn = fns[m]
        now = int(q["asked_after"].split("-u")[1])
        bs = [b for b in boards if (b.get("basedOnSeq") or 0) <= now]
        rows.append({"id": q["id"], "asked_in": m, "type": q["type"], "question": q["question"], "gold": q["gold_answer"],
                     "expect": q["expect"], "brief": _board_brief(bs[-1]) if bs else "",
                     "lines": [u for u in allines if u["seq"] <= now], "hits": fn(q["question"], 5)})
    (INP / "eval.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"e2e {len(cases)}개, eval {len(rows)}개 → {INP}")


class Cached:
    """같은 (시스템, 사용자 글, 표본) 이면 캐시의 원문을 쓴다. 없을 때만 모델을 부른다."""

    def __init__(self, llm, path, sample):
        self.llm, self.path, self.sample = llm, path, sample
        self.cache = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self.new = [0, 0, 0]

    def generate(self, system, user, timeout_s):
        k = hashlib.sha256(f"{self.sample}\n{system}\n{user}".encode()).hexdigest()[:24]
        if k not in self.cache:
            if self.llm is None:
                raise SystemExit("캐시에 없는 호출 (--cache-only)")
            r = self.llm.generate(system, user, timeout_s)
            self.cache[k] = {"text": r.text, "in": r.input_tokens or 0, "out": r.output_tokens or 0}
            self.new[0] += 1; self.new[1] += self.cache[k]["in"]; self.new[2] += self.cache[k]["out"]
            self.path.write_text(json.dumps(self.cache, ensure_ascii=False, indent=1), encoding="utf-8")
        return type("R", (), {"text": self.cache[k]["text"]})()


def run(versions, samples, sets, cache_only):
    from wherewe.agents import answer3 as A
    from wherewe.eval.run_eval import JUDGE
    llm = None
    if not cache_only:
        from wherewe.team_api import make_llm
        llm, _ = make_llm(RAG_LLM_PROVIDER="openai")
    res = json.loads(RES.read_text(encoding="utf-8")) if RES.exists() else {}
    spent = [0, 0, 0]
    for st in sets:
        cases = json.loads((INP / f"{st}.json").read_text(encoding="utf-8"))
        if st == "eval":                                    # 2단계는 바꾼 줄이 영향을 줄 질문만 (기준 문서 3절)
            cases = [q for q in cases if q["type"] in ("past_minutes", "both", "none")]
        for v in versions:
            for s in samples:
                c = Cached(llm, CACHE, s)
                jc = Cached(llm, JCACHE, s)
                out = {}
                for q in cases:
                    raw = c.generate(A.prompt_text(v), A.build_user(q["question"], q["brief"], q["lines"], q["hits"]), 40.0).text
                    r = A.check_answer(raw, q["lines"], q["hits"])
                    row = {"status": r["status"], "meeting": r["meeting"], "past": r["past"], "notes": r["notes"], "raw": raw}
                    e = q["expect"]
                    row["boxOk"] = (bool(r["meeting"]) == e["meeting_box"] and bool(r["past"]) == e["past_minutes_box"]
                                    and (r["status"] == "not_found") == e["not_found"])
                    if st == "e2e":
                        mt = (r["meeting"] or {}).get("text", "")
                        row["meetingOk"] = q["meetingMust"] in mt and q["meetingSeq"] in (r["meeting"] or {}).get("cites", [])
                        row["pastOk"] = q["pastMust"] in (r["past"] or {}).get("text", "")
                        o = A._parse(raw) or {}
                        row["modelMeeting"] = bool(((o.get("meeting") or {}).get("text") or "").strip())   # 검사 전 모델이 회의 칸을 썼나
                    elif q["type"] != "none" and r["status"] == "answered":
                        txt = " ".join(x["text"] for x in (r["meeting"], r["past"]) if x)
                        j = jc.generate(JUDGE, f"질문: {q['question']}\n정답 요약: {q['gold']}\n모델의 답: {txt}", 40.0).text
                        try:
                            row["same"] = bool(json.loads(j[j.index("{"):j.rindex("}") + 1]).get("same"))
                        except ValueError:
                            row["same"] = None
                    out[q["id"]] = row
                res[f"{st}|{v}|s{s}"] = out
                for i in range(3):
                    spent[i] += c.new[i] + jc.new[i]
                print(f"{st} {v} s{s} 끝 (새 호출 {c.new[0] + jc.new[0]})", flush=True)
    RES.parent.mkdir(parents=True, exist_ok=True)
    RES.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    cost = spent[1] / 1e6 * PRICE_IN + spent[2] / 1e6 * PRICE_OUT
    print(f"새 호출 {spent[0]}번, 입력 {spent[1]} · 출력 {spent[2]} 토큰, ${cost:.4f}")


def report():
    from wherewe.agents.answer3 import check_answer
    res = json.loads(RES.read_text(encoding="utf-8"))
    evalq = {q["id"]: q for q in json.loads((INP / "eval.json").read_text(encoding="utf-8")) if q["type"] in ("past_minutes", "both", "none")}
    cases = {**evalq, **{q["id"]: q for q in json.loads((INP / "e2e.json").read_text(encoding="utf-8"))}}
    for key in sorted(res):
        st, v, s = key.split("|")
        rows = res[key]
        # R2 효과: 같은 원문을 고치기 전 검사(글 안 번호 안 읽음)로 다시 검사해 결과가 달라지는 답 (새 호출 0)
        r2 = [k for k, r in rows.items()
              if (lambda o: (bool(o["meeting"]), bool(o["past"])) != (bool(r["meeting"]), bool(r["past"])))(
                  check_answer(r["raw"], cases[k]["lines"], cases[k]["hits"], inline_cites=False))]
        if st == "e2e":
            print(key, {k: (r["modelMeeting"], r["meetingOk"], r["pastOk"], r["notes"]) for k, r in rows.items()}, "R2 로 달라짐", r2)
            continue
        extra_ids = [k for k, r in rows.items() if r["meeting"] and not evalq[k]["expect"]["meeting_box"]]
        print(f"  {key} 회의 칸 더 씀: {extra_ids}  R2 로 달라짐: {r2}")
        n = len(rows)
        box = sum(r["boxOk"] for r in rows.values())
        ex = [k for k in rows if evalq[k]["type"] != "none"]
        same = sum(1 for k in ex if rows[k].get("same"))
        extra = sum(1 for k, r in rows.items() if r["meeting"] and not evalq[k]["expect"]["meeting_box"])
        miss = sum(1 for k, r in rows.items() if not r["meeting"] and evalq[k]["expect"]["meeting_box"])
        none_ok = sum(1 for k, r in rows.items() if evalq[k]["type"] == "none" and r["status"] == "not_found")
        dropped = sum(len(r["notes"]) for r in rows.values())
        print(f"{key}: 칸 구분 {box}/{n}, 답 정확도 {same}/{len(ex)}, 회의 칸 더 씀 {extra}, 회의 칸 빠짐 {miss}, "
              f"없음 {none_ok}/{n - len(ex)}, 버린 칸 {dropped}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--versions", default="v1,v2")
    ap.add_argument("--samples", default="0,1,2")
    ap.add_argument("--set", default="e2e,eval")
    ap.add_argument("--cache-only", action="store_true", help="모델을 부르지 않는다. 캐시에 없으면 멈춘다")
    a = ap.parse_args()
    if a.build:
        build()
    if a.run:
        run(a.versions.split(","), [int(x) for x in a.samples.split(",")], a.set.split(","), a.cache_only)
    if a.report:
        report()


if __name__ == "__main__":
    main()
