"""재생이 남긴 보드 순서(out/replay/<M>/boards.jsonl)를 ①에게 한 장씩 보여 주고, 정답 라벨과 맞춰 본다.
사용: python -m wherewe.agents.run_agent1 A1 --mode agent|fixed --provider echo|openai
회의 중에는 미래 줄을 못 본다 (보드의 basedOnSeq 까지만 읽힌다).
"""
import argparse, json, os, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.agents.agent1 import Agent1          # noqa: E402
from wherewe.agents.tools import Toolbox          # noqa: E402

SYN = ROOT / "wherewe/data/synthetic"


def with_speaker(meeting):
    """시리즈 G 부터 발언을 서버가 받는 모양("이름: 말")으로 넘긴다 (docs/SERIES_G_EVAL.md 3-1절). A~F 는 예전처럼 글만."""
    return meeting[0] >= "G"


def load_utterances(meeting):
    rows = [json.loads(l) for l in open(SYN / f"{meeting}.script.jsonl", encoding="utf-8") if '"speaker"' in l]
    sp = with_speaker(meeting)
    return [{"seq": i + 1, "text": f"{r['speaker']}: {r['text']}" if sp else r["text"]} for i, r in enumerate(rows)]


class HeuristicLLM:
    """연결 확인용 가짜. 판단 품질을 재는 데 쓰지 않는다. 읽고 → 둘 다 비면 알림 → 아니면 안 함."""
    name = model = "heuristic"

    class R:
        def __init__(self, t): self.text = t

    def generate(self, system, user, timeout_s):
        if system.startswith("아래 새 발언"):                                          # 새 발언 읽기(고정): 고를 줄 없음
            return self.R('{"claims": []}')
        if system.startswith("새 발언(창)"):
            return self.R('{"alerts": []}')
        if "방금 들어온 발언(창)" in system:                                            # 새 발언 읽기(에이전트): 바로 끝
            return self.R(json.dumps({"final": {"decision": "안 함", "reason": "연결 확인용"}}, ensure_ascii=False))
        if system.startswith("너는 회의 중에") and "[답하는 방식]" not in system:      # fixed
            both = "owner, due" in user
            ev = [int(x) for x in re.findall(r"근거 줄: \[([\d, ]+)\]", user)[0].split(",")] if "근거 줄:" in user else []
            return self.R(json.dumps({"decision": "알림" if both else "안 함", "kind": "missing_owner_or_due",
                                      "text": "담당과 기한이 아직 안 나왔어요", "evidence_seqs": ev, "reason": "둘 다 비어 있음"}, ensure_ascii=False))
        if "[도구 get_utterances" not in user:
            ev = [int(x) for x in re.findall(r"근거 줄: \[([\d, ]+)\]", user)[0].split(",")]
            return self.R(json.dumps({"tool": "get_utterances", "args": {"seqs": ev}}))
        if "owner, due" in user and "[도구 emit_alert" not in user:
            ev = [int(x) for x in re.findall(r"근거 줄: \[([\d, ]+)\]", user)[0].split(",")]
            iid = re.findall(r"번호 (\S+):", user)[0]
            return self.R(json.dumps({"tool": "emit_alert", "args": {"kind": "missing_owner_or_due", "text": "담당과 기한이 아직 안 나왔어요",
                                      "evidence_seqs": ev, "reason": "둘 다 비어 있음", "item_id": iid}}))
        return self.R(json.dumps({"final": {"decision": "알림" if "[도구 emit_alert] {\"ok\": true" in user else "안 함", "reason": "연결 확인용"}}))


def load_boards(meeting):
    seen, out = set(), []
    for l in open(ROOT / f"out/replay/{meeting}/boards.jsonl", encoding="utf-8"):
        r = json.loads(l)
        p = r["payload"]
        if r["url"].endswith("agenda-board") and isinstance(p, dict) and p.get("version") not in seen:
            seen.add(p.get("version")); out.append(p)
    return out


def seq(uid):          # "A1-u057" -> 57
    return int(uid.split("-u")[1])


def score(meeting, alerts):
    lab = json.load(open(SYN / f"{meeting}.labels.json", encoding="utf-8"))
    items = {a["id"]: {seq(e) for e in a["evidence"]} for a in lab["action_items"]}
    from wherewe.agents.run_agent2 import conflict_evidence, wide_conflicts
    for c in lab["plants"].get("conflict", []):          # 충돌 알림: 충돌하는 발언이 근거 (G 부터 바뀐 결정의 제안·확정 줄까지, SERIES_G_EVAL.md 3절)
        items[c["id"]] = conflict_evidence(lab, c, wide_conflicts(meeting))
    non = {n["id"]: {seq(u) for u in n["utterances"]} for n in lab["non_items"]}
    for t in lab["plants"].get("trap", []):              # 함정(충돌처럼 보이지만 아님): 알리면 안 된다
        non[t["id"]] = {seq(u) for u in t["utterances"]}
    res = {"expected": [], "silentViolations": [], "extra": []}
    hit = set()
    for e in lab["expected_alerts"]["agent1"]:
        ok = [a for a in alerts if set(a["evidenceSeqs"]) & items[e["item"]]]
        late = seq(e["after"])
        res["expected"].append({"item": e["item"], "alerted": bool(ok), "atSeq": ok[0]["atSeq"] if ok else None,
                                "afterSeq": late, "timely": bool(ok) and ok[0]["atSeq"] >= late})
        hit |= {id(a) for a in ok}
    for a in alerts:
        bad = [k for k, v in non.items() if set(a["evidenceSeqs"]) & v]
        if bad:
            res["silentViolations"].append({"alert": a["text"], "nonItems": bad})
        elif id(a) not in hit:
            res["extra"].append({"text": a["text"], "evidenceSeqs": a["evidenceSeqs"], "atSeq": a["atSeq"]})
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("meeting"); ap.add_argument("--mode", default="agent", choices=["agent", "fixed"])
    ap.add_argument("--provider", default="echo", choices=["echo", "openai"]); ap.add_argument("--max-calls", type=int, default=200)
    ap.add_argument("--tag", default="", help="반복 실행 구분용 이름 (결과 파일에 붙는다)")
    ap.add_argument("--scan", action="store_true", help="새 발언 읽기(6줄 창)도 함")
    ap.add_argument("--past", action="store_true", help="지난 회의록 검색을 연결 (docker DB 필요)")
    a = ap.parse_args()
    if a.provider == "openai":
        from wherewe.team_api import make_llm
        real, tmo = make_llm(RAG_LLM_PROVIDER="openai")
        class Cap:                                   # 총 호출 상한 (비용 보호)
            name, model = real.name, real.model
            n, tin, tout = 0, 0, 0
            def generate(self, s, u, t):
                Cap.n += 1
                if Cap.n > a.max_calls: raise RuntimeError(f"총 호출 상한 {a.max_calls} 도달")
                r = real.generate(s, u, tmo)
                Cap.tin += getattr(r, "input_tokens", None) or 0          # 실제 비용을 보고하려고 토큰을 센다
                Cap.tout += getattr(r, "output_tokens", None) or 0
                return r
        llm = Cap()
    else:
        llm = HeuristicLLM()
    utt = load_utterances(a.meeting)
    search_fn = None
    if a.past:
        from wherewe.agents.past_minutes import make_search_fn
        search_fn = make_search_fn(a.meeting)
    import json as _j
    names = [x["name"] for x in _j.load(open(SYN / "agendas" / f"{a.meeting}.agendas.json", encoding="utf-8"))["attendees"]]
    tb = Toolbox({}, utt, search_fn=search_fn, names=names)
    ag = Agent1(llm, tb, mode=a.mode)
    boards = load_boards(a.meeting)
    scanned = 0
    def scan_until(end, board):
        nonlocal scanned
        while scanned + 6 <= end or (end >= len(utt) and scanned < len(utt)):
            hi = min(scanned + 6, len(utt))
            ag.scan(utt[scanned:hi], board)
            scanned = hi
    for b in boards:
        ag.step(b)
        if a.scan:
            scan_until(b.get("basedOnSeq") or 0, b)
    if a.scan:
        scan_until(len(utt), boards[-1])             # 남은 발언까지
    ag.finish(boards[-1])                            # 회의가 끝났다: 남은 보류를 마무리한다
    res = score(a.meeting, tb.alerts)
    out = ROOT / f"out/agent1/{a.meeting}"
    out.mkdir(parents=True, exist_ok=True)
    json.dump({"meeting": a.meeting, "mode": a.mode, "provider": a.provider, "boards": len(boards), "llmCalls": ag.llm_calls, "modelErrors": ag.model_errors,
               "usage": {"input_tokens": getattr(llm, "tin", 0), "output_tokens": getattr(llm, "tout", 0),
                         "costUSD": round(getattr(llm, "tin", 0) * 0.10 / 1e6 + getattr(llm, "tout", 0) * 0.50 / 1e6, 5)},
               "alerts": tb.alerts, "rechecks": tb.rechecks, "held": sorted(ag.held), "log": ag.log, "score": res},
              open(out / f"{a.mode}{'_past' if a.past else ''}{'_scan' if a.scan else ''}{('_' + a.tag) if a.tag else ''}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{a.meeting} {a.mode}/{a.provider}: 보드 {len(boards)}장, 모델 호출 {ag.llm_calls}번(실패 {ag.model_errors}번), 알림 {len(tb.alerts)}개, 보류 대기 {len(tb.rechecks)}개")
    print("정답 알림:", json.dumps(res["expected"], ensure_ascii=False))
    print("가만있어야 했는데 낸 알림:", len(res["silentViolations"]), "/ 정답 밖 알림:", len(res["extra"]))


if __name__ == "__main__":
    main()
