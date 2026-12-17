"""② 확인 목록 서버 방식 평가 (기준: wherewe/docs/REVIEW_SERVER_EVAL.md).

같은 팀 보드·같은 ① 기록으로 S0(① 기록 없음) / S1(서버 방식) / S1-묶기 전을 돌려 정답과 맞춰 본다.
모델 답은 wherewe/eval/cache/review_server/ 에 원문으로 저장하고, 같은 질문은 캐시에서 읽는다.

실행
  python -m wherewe.eval.review_server dev --estimate          # 모델 안 부르고 새로 부를 호출 수·토큰만 센다 (0원)
  python -m wherewe.eval.review_server dev --samples 0 1 2     # 진짜 모델 (캐시에 없는 것만 부른다)
검색은 시험 DB 의 팀 pgvector 를 쓴다 (RAG_DATABASE_URL=$RAG_TEST_DATABASE_URL).
"""
import argparse
import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.agents.agent2 import review                       # noqa: E402
from wherewe.agents.run_agent2 import expected, prev_minutes_path  # noqa: E402
from wherewe.agents.tools import Toolbox                       # noqa: E402
from wherewe.api.store import board_todos                      # noqa: E402

SYN = ROOT / "wherewe/data/synthetic"
DATA = ROOT / "wherewe/eval/inputs/review_server"
CACHE = ROOT / "wherewe/eval/cache/review_server"
RESULTS = ROOT / "wherewe/eval/results/review_server"
ORDER = ["A1", "A2", "A3", "A4", "A5", "A6", "B1", "B2", "B3", "B4", "C1", "C2", "C3", "C4", "D1", "D2", "D3", "D4", "E1", "E2", "E3", "E4",
         "F1", "F2", "F3", "F4", "G1", "G2", "G3", "G4", "H1", "H2", "H3", "H4"]
SETS = {"dev": ["A1", "A2", "A3", "B1"], "final": ["A4", "A5", "A6"]}   # B2~B4 는 정답 확정 뒤에만 최종에 넣는다
MODES = ["S0", "S1", "S1-nomerge"]
PRICE_IN, PRICE_OUT = 0.10 / 1e6, 0.50 / 1e6
ECHO = '{"conflicts": [], "items": []}'


def load(path):
    return json.load(open(path, encoding="utf-8"))


def prev_meeting(m):
    before = [x for x in ORDER[:ORDER.index(m)] if x[0] == m[0]]
    return before[-1] if before else None


class CachedLLM:
    """같은 (system, user, 표본 번호) 는 한 번만 부른다. estimate 이면 부르지 않고 새로 부를 것만 센다."""

    def __init__(self, meeting, sample, llm=None, estimate=False):
        self.meeting, self.sample, self.llm, self.estimate = meeting, sample, llm, estimate
        self.new_calls, self.new_in, self.new_out, self.cached = 0, 0, 0, 0
        self.seen = set()                       # estimate 때 같은 질문을 두 번 세지 않는다

    def _path(self, system, user):
        key = hashlib.sha256((system + "\n\n" + user).encode()).hexdigest()[:16]
        return CACHE / self.meeting / f"{key}.s{self.sample}.json"

    def generate(self, system, user, timeout_s):
        p = self._path(system, user)
        if p.exists():
            self.cached += 1
            text = load(p)["text"]
        elif self.estimate and p in self.seen:
            self.cached += 1
            text = ECHO
        elif self.estimate:
            self.seen.add(p)
            import tiktoken
            enc = tiktoken.get_encoding("o200k_base")
            self.new_calls += 1
            self.new_in += len(enc.encode(system)) + len(enc.encode(user))
            text = ECHO
        else:
            r = self.llm.generate(system, user, timeout_s)
            text = r.text
            tin, tout = getattr(r, "input_tokens", None) or 0, getattr(r, "output_tokens", None) or 0
            self.new_calls += 1
            self.new_in += tin
            self.new_out += tout
            p.parent.mkdir(parents=True, exist_ok=True)
            json.dump({"meeting": self.meeting, "sample": self.sample, "system": system, "user": user, "text": text,
                       "input_tokens": tin, "output_tokens": tout}, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        return type("R", (), {"text": text})()


def score(meeting, items):
    """기준 문서 3절. 정답마다 첫 대응 항목만 맞음, 두 번째부터 중복."""
    lab = load(SYN / f"{meeting}.labels.json")
    exp = expected(meeting)
    rows, owner = [], {}                         # owner: 항목 번호 → 처음 대응한 정답
    for kind, iid, ev in exp:
        hit = [i for i, it in enumerate(items)
               if (it["kind"] == kind or kind in it.get("alsoKinds", ())) and set(it["evidenceSeqs"]) & ev]
        first = [i for i in hit if i not in owner]
        if first:
            owner[first[0]] = iid
        rows.append({"item": iid, "kind": kind, "found": bool(hit)})
    matched_any = {i for i, it in enumerate(items) for kind, iid, ev in exp
                   if (it["kind"] == kind or kind in it.get("alsoKinds", ())) and set(it["evidenceSeqs"]) & ev}
    dup = len(matched_any - set(owner))
    done_ev = []
    from wherewe.agents.run_agent1 import seq
    for c in lab.get("carry_in", []):
        if not c["resolution"].startswith("ongoing"):
            done_ev.append((c["item"], c["resolution"], {seq(e) for e in c["evidence"]}))
    wrong_carry = [{"item": cid, "resolution": res, "target": it["target"][:60]} for it in items
                   if it["kind"] == "carry_over" or "carry_over" in it.get("alsoKinds", ())
                   for cid, res, ev in done_ev if set(it["evidenceSeqs"]) & ev]
    outside = [{"kind": it["kind"], "alsoKinds": it.get("alsoKinds", []), "target": it["target"][:80], "why": it["why"][:80],
                "evidenceSeqs": it["evidenceSeqs"]} for i, it in enumerate(items) if i not in matched_any]
    return {"expected": rows, "found": sum(r["found"] for r in rows), "total": len(rows), "listSize": len(items),
            "correctStrict": len(owner), "correctLoose": len(matched_any), "duplicates": dup,
            "wrongCarry": wrong_carry, "outside": outside}


def run_one(meeting, mode, llm):
    rows = [json.loads(line) for line in open(SYN / f"{meeting}.script.jsonl", encoding="utf-8") if '"speaker"' in line]
    utt = [{"seq": i + 1, "text": r["text"]} for i, r in enumerate(rows)]
    board = load(DATA / f"boards/{meeting}.json")
    from wherewe.agents.past_minutes import make_search_fn
    tb = Toolbox(board, utt, search_fn=make_search_fn(meeting))
    if mode == "S0":
        return review(tb, llm, a1=None, prev_minutes=prev_minutes_path(meeting), merge=False)
    a1 = load(DATA / f"a1/{meeting}.json")
    a1 = None if a1["modelErrors"] else {"alerts": a1["alerts"], "held": a1["held"]}   # 서버와 같음: 모델 오류가 있으면 안 넘김
    pm = prev_meeting(meeting)
    past = board_todos(load(DATA / f"boards/{pm}.json")) if pm else []
    return review(tb, llm, a1=a1, past_todos=past, merge=(mode == "S1"), late_board=False)   # 1차 재현: 그 뒤 고침은 끔


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("set", choices=list(SETS))
    ap.add_argument("--samples", type=int, nargs="+", default=[0])
    ap.add_argument("--estimate", action="store_true")
    a = ap.parse_args()
    base = None
    if not a.estimate:
        from wherewe.team_api import make_llm
        base, _ = make_llm(RAG_LLM_PROVIDER="openai")
    tag = f"{a.set}_s{''.join(map(str, a.samples))}"
    if a.set == "final" and not a.estimate and (RESULTS / f"{tag}.json").exists():
        sys.exit(f"최종은 한 번만 돌린다: {RESULTS / f'{tag}.json'} 가 이미 있음 (기준 문서 6절)")
    total = {"calls": 0, "in": 0, "out": 0, "cached": 0}
    results = []
    for s in a.samples:
        for m in SETS[a.set]:
            llm = CachedLLM(m, s, base, a.estimate)
            for mode in MODES:
                res = run_one(m, mode, llm)
                results.append({"sample": s, "meeting": m, "mode": mode, "items": res["items"],
                                "modelErrors": res["modelErrors"], "score": score(m, res["items"])})
            for k, v in (("calls", llm.new_calls), ("in", llm.new_in), ("out", llm.new_out), ("cached", llm.cached)):
                total[k] += v
    cost = total["in"] * PRICE_IN + total["out"] * PRICE_OUT
    if a.estimate:
        print(f"새로 부를 호출 {total['calls']}번, 입력 약 {total['in']} 토큰 (출력은 호출당 약 300 으로 잡으면 "
              f"${total['in'] * PRICE_IN + total['calls'] * 300 * PRICE_OUT:.4f}), 캐시 {total['cached']}번")
        return
    RESULTS.mkdir(parents=True, exist_ok=True)
    json.dump({"set": a.set, "samples": a.samples, "newCalls": total, "costUSD": round(cost, 5), "results": results},
              open(RESULTS / f"{tag}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"새 호출 {total['calls']}번 (입력 {total['in']} / 출력 {total['out']} 토큰, ${cost:.4f}), 캐시 {total['cached']}번")
    for mode in MODES:
        for s in a.samples:
            rs = [r["score"] for r in results if r["mode"] == mode and r["sample"] == s]
            f, t, n = sum(r["found"] for r in rs), sum(r["total"] for r in rs), sum(r["listSize"] for r in rs)
            cs, cl = sum(r["correctStrict"] for r in rs), sum(r["correctLoose"] for r in rs)
            d, wc = sum(r["duplicates"] for r in rs), sum(len(r["wrongCarry"]) for r in rs)
            print(f"{mode:11s} s{s}: 재현 {f}/{t}, 목록 {n}개, 정밀(엄격) {cs}/{n}, 정밀(예전) {cl}/{n}, 중복 {d}, 틀린 이어서 {wc}")


if __name__ == "__main__":
    main()
