"""② 2차 진단 (공식 숫자 아님, 기준 문서 결과 절 "진단"). 최종을 돌린 뒤에 찾은 원인을 캐시만으로 확인한다 (새 호출 0, 0원).

원인: ② 충돌 판단(JUDGE_PAST)에 넘기는 입력에 결정의 오늘 근거 줄 번호가 없어, 모델이 evidence_seqs 에 결정 번호(0, 1, …)를 적는다.
진단: 모델 답은 캐시 그대로 두고, evidence_seqs 를 "그 결정 번호의 근거 줄"로 바꿔 끼운 뒤 S1 을 다시 채점한다.

실행: python -m wherewe.eval.review_server_2_diag
"""
import json

from wherewe.agents import agent2
from wherewe.eval import review_server_2 as ev
from wherewe.eval.review_server import CachedLLM, score


class DecisionEvidence:
    """충돌 판단 답의 evidence_seqs 를 결정 번호 → 그 결정의 근거 줄로 바꾼다. 다른 답은 그대로."""

    def __init__(self, inner, board):
        self.inner = inner
        self.decisions = [d["evidenceSeqs"] for a in board.get("agendas", []) for d in a.get("decisionPoints", []) if d["status"] == "DECIDED"]

    def generate(self, system, user, timeout_s):
        r = self.inner.generate(system, user, timeout_s)
        if system != agent2.JUDGE_PAST:
            return r
        try:
            out = json.loads(r.text)
        except ValueError:
            return r
        for c in out.get("conflicts") or []:
            d = c.get("decision")
            d = int(d) if isinstance(d, str) and d.strip().isdigit() else d
            if isinstance(d, int) and 0 <= d < len(self.decisions):
                c["evidence_seqs"] = self.decisions[d]
        return type("R", (), {"text": json.dumps(out, ensure_ascii=False)})()


def main():
    rows = []
    for s in (0, 1, 2):
        for m in ev.SETS["final"]:
            board = ev.load(ev.DATA / f"boards/{m}.json")
            llm = DecisionEvidence(CachedLLM(m, s, None, estimate=False), board)
            res = ev.run_one(m, "S1", llm)
            rows.append({"sample": s, "meeting": m, "score": score(m, res["items"]), "items": res["items"]})
            assert llm.inner.new_calls == 0, "진단은 캐시만 쓴다"
    for s in (0, 1, 2):
        rs = [r["score"] for r in rows if r["sample"] == s]
        f, t, n = sum(r["found"] for r in rs), sum(r["total"] for r in rs), sum(r["listSize"] for r in rs)
        cs = sum(r["correctStrict"] for r in rs)
        print(f"S1+결정근거 s{s}: 재현 {f}/{t} {ev.by_kind(rs)}, 목록 {n}개, 정밀(엄격) {cs}/{n}")
    with open(ev.RESULTS / "diag_decision_evidence.json", "w", encoding="utf-8") as f:
        json.dump({"note": "공식 숫자 아님. 충돌 판단의 evidence_seqs 를 결정 근거 줄로 바꿔 끼운 진단 (캐시만, 0원)", "results": rows},
                  f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
