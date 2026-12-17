"""② 확인 목록 평가 2차 (기준: wherewe/docs/REVIEW_SERVER_EVAL_2.md).

같은 팀 보드·같은 ① 기록으로 S0 / S1 / S1-고치기 전 / S1-보드 를 돌려 정답과 맞춰 본다.
모델 답 캐시·채점은 1차(review_server.py)와 같은 것을 쓴다. 같은 질문은 1차 캐시에서 읽는다.

실행
  python -m wherewe.eval.review_server_2 dev --estimate          # 모델 안 부르고 새로 부를 호출 수·토큰만 센다 (0원)
  python -m wherewe.eval.review_server_2 dev --samples 0 1 2     # 진짜 모델 (캐시에 없는 것만 부른다)
검색은 시험 DB 의 팀 pgvector 를 쓴다 (RAG_DATABASE_URL=$RAG_TEST_DATABASE_URL).
"""
import argparse
import json
import re
import sys

from wherewe.agents.agent2 import review
from wherewe.agents.run_agent2 import prev_minutes_path
from wherewe.agents.tools import Toolbox
from wherewe.api.store import board_todos, minutes_todos
from wherewe.eval.review_server import (
    DATA,
    PRICE_IN,
    PRICE_OUT,
    ROOT,
    SYN,
    CachedLLM,
    load,
    prev_meeting,
    score,
)

RESULTS = ROOT / "wherewe/eval/results/review_server_2"
SETS = {"dev": ["A1", "A2", "A3", "A4", "A5", "A6", "B1"],
        "final": ["C1", "C2", "C3", "C4", "D1", "D2", "D3", "D4", "E1", "E2", "E3", "E4"],
        "f": ["F1", "F2", "F3", "F4"],
        "g": ["G1", "G2", "G3", "G4"],
        "h": ["H1", "H2", "H3", "H4"]}       # 시리즈 F (docs/SERIES_F_EVAL.md): ① 을 표본마다 따로 돌려 그 표본의 기록을 ② 에 넘긴다
MODES = ["S0", "S1", "S1-before", "S1-board"]
EXTRA_MODES = ["S1-a1fix",   # ① 충돌 막힘 고친 뒤 다시 돌린 ① 기록 (docs/ASSISTANT_CONFLICT_RECHECK.md, 참고)
               "S1-dec",     # ① 이 결정을 되풀이한 보드 할 일에 낸 빈 담당·기한 알림을 막은 뒤 (docs/REVIEW_DECISION_NOISE.md)
               "S1-carry",   # S1-dec + 같은 줄의 빈 담당·지난 할 일 이어서 묶기 (docs/REVIEW_CARRY_MERGE.md)
               "S1-scan",    # S1-carry + 새 발언 읽기 알림 잡음 막기 규칙 A·B (docs/SCAN_ALERT_NOISE.md)
               "S1-late"]    # S1-scan + 보드보다 먼저 읽은 창의 알림을 마지막 보드로 다시 맞추기 (docs/SCAN_BEFORE_BOARD.md)
KINDS = ["open_todo", "conflict", "weak", "carry_over"]


def minutes_doc(path):
    """가상 확정 회의록(팀 형식) → 화면 회의록 모양(절마다 줄 목록). 서버는 화면이 저장한 이 모양을 store.minutes_todos 로 읽는다.
    가상 회의록은 담당·기한이 줄 글 안에 "(현우, 2026-11-11)" 로 들어 있어 따로 떼지 않는다."""
    if not path:
        return None
    doc = []
    for sec in load(path)["sections"]:
        lines = [re.sub(r"^-\s*", "", ln).strip() for ln in sec["content"].splitlines()]
        doc.append({"title": sec["title"], "items": [{"text": ln} for ln in lines if ln and "해당 내용 없음" not in ln]})
    return doc


def run_one(meeting, mode, llm, sample=0):
    from wherewe.agents.run_agent1 import load_utterances
    utt = load_utterances(meeting)                                   # G 부터 "이름: 말" (SERIES_G_EVAL.md 3-1절)
    board = load(DATA / f"boards/{meeting}.json")
    from wherewe.agents.past_minutes import make_search_fn
    tb = Toolbox(board, utt, search_fn=make_search_fn(meeting))
    if mode == "S0":
        return review(tb, llm, a1=None, prev_minutes=prev_minutes_path(meeting), merge=False)
    a1 = load(DATA / (f"a1_recheck/{meeting}.s{sample}.json" if mode == "S1-a1fix"
                      else f"a1_{meeting[0].lower()}/{meeting}.s{sample}.json" if meeting[0] in "FGH" else f"a1/{meeting}.json"))
    a1 = None if a1["modelErrors"] else {"alerts": a1["alerts"], "held": a1["held"]}   # 서버와 같음: 모델 오류가 있으면 안 넘김
    if mode in ("S1-dec", "S1-carry", "S1-scan", "S1-late") and a1:            # 지금 emit_alert 가 막을 알림만 뺀다. 이 ① 기록은 겹침 줄이기(#35) 전 것이라 빼도 풀려나는 알림이 없다
        gone = []
        if mode in ("S1-scan", "S1-late"):                            # 규칙 A·B 는 emit_alert 와 같은 순서로 다시 넣어 본다 (scan_noise_check.replay)
            from wherewe.eval.scan_noise_check import replay
            _, by_a, by_b = replay(a1["alerts"], board, utt)
            gone = by_a + by_b
        a1 = {**a1, "alerts": [al for al in a1["alerts"] if not (al["kind"] == "missing_owner_or_due" and tb.echo_todo(al.get("itemId"))) and al not in gone]}
    pm = prev_meeting(meeting)
    if mode == "S1-board":
        past = board_todos(load(DATA / f"boards/{pm}.json")) if pm else []
    else:
        past = minutes_todos(minutes_doc(prev_minutes_path(meeting)))
    return review(tb, llm, a1=a1, past_todos=past, merge=True, fixes=(mode != "S1-before"), carry_lines=(mode in ("S1-carry", "S1-scan", "S1-late")),
                  late_board=(mode == "S1-late"))


def by_kind(rs):
    out = {}
    for k in KINDS:
        rows = [e for r in rs for e in r["expected"] if e["kind"] == k]
        if rows:
            out[k] = f"{sum(e['found'] for e in rows)}/{len(rows)}"
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("set", choices=list(SETS))
    ap.add_argument("--samples", type=int, nargs="+", default=[0])
    ap.add_argument("--estimate", action="store_true")
    ap.add_argument("--modes", nargs="+", default=MODES, choices=MODES + EXTRA_MODES)
    a = ap.parse_args()
    base = None
    if not a.estimate:
        from wherewe.team_api import make_llm
        base, _ = make_llm(RAG_LLM_PROVIDER="openai")
    tag = f"{a.set}_s{''.join(map(str, a.samples))}" + ("" if a.modes == MODES else "_" + "_".join(a.modes))
    if a.set in ("final", "f", "g", "h") and not a.estimate and (RESULTS / f"{tag}.json").exists():
        sys.exit(f"최종은 한 번만 돌린다: {RESULTS / f'{tag}.json'} 가 이미 있음 (기준 문서 8절)")
    total = {"calls": 0, "in": 0, "out": 0, "cached": 0}
    results = []
    for s in a.samples:
        for m in SETS[a.set]:
            llm = CachedLLM(m, s, base, a.estimate)
            for mode in a.modes:
                res = run_one(m, mode, llm, s)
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
    with open(RESULTS / f"{tag}.json", "w", encoding="utf-8") as f:
        json.dump({"set": a.set, "samples": a.samples, "modes": a.modes, "newCalls": total, "costUSD": round(cost, 5), "results": results},
                  f, ensure_ascii=False, indent=1)
    print(f"새 호출 {total['calls']}번 (입력 {total['in']} / 출력 {total['out']} 토큰, ${cost:.4f}), 캐시 {total['cached']}번")
    for mode in a.modes:
        for s in a.samples:
            rs = [r["score"] for r in results if r["mode"] == mode and r["sample"] == s]
            f, t, n = sum(r["found"] for r in rs), sum(r["total"] for r in rs), sum(r["listSize"] for r in rs)
            cs, d, wc = sum(r["correctStrict"] for r in rs), sum(r["duplicates"] for r in rs), sum(len(r["wrongCarry"]) for r in rs)
            errs = sum(r["modelErrors"] for r in results if r["mode"] == mode and r["sample"] == s)
            print(f"{mode:10s} s{s}: 재현 {f}/{t} {by_kind(rs)}, 목록 {n}개, 정밀(엄격) {cs}/{n}, 중복 {d}, 틀린 이어서 {wc}"
                  + (f", 모델 오류 {errs}" if errs else ""))


if __name__ == "__main__":
    main()
