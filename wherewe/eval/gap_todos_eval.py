"""보드에 없는 할 일 찾기 평가 (기준: wherewe/docs/GAP_TODOS.md).

저장소의 팀 보드(평가 때 팀 서버로 만든 마지막 보드)와 대본으로 find_gap_todos 를 돌려 라벨 할 일과 맞춘다. 팀 서버는 다시 부르지 않는다.
모델 답은 wherewe/eval/cache/gap_todos/<회의>/<질문 해시>.s<표본>.json 에 원문으로 남는다 (같은 질문·표본은 다시 부르지 않음).

실행
  python -m wherewe.eval.gap_todos_eval dev --estimate              # 모델 안 부르고 새로 부를 호출 수·입력 토큰만 센다 (0원)
  python -m wherewe.eval.gap_todos_eval dev --samples 0 1 2         # 진짜 모델 (캐시에 없는 것만 부른다)
  python -m wherewe.eval.gap_todos_eval final --samples 0 1 2       # 최종 (GAP_TODOS.md 의 최종 기준을 커밋한 뒤 한 번만)
"""
import argparse
import hashlib
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.agents.gap_todos import PROMPT_VERSION, SYSTEM, build_user, check, find_gap_todos, _parse  # noqa: E402

SYN = ROOT / "wherewe/data/synthetic"
BOARDS = ROOT / "wherewe/eval/inputs/review_server/boards"
CACHE = ROOT / "wherewe/eval/cache/gap_todos"
RESULTS = ROOT / "wherewe/eval/results/gap_todos"
PRICE_IN, PRICE_OUT = 0.10 / 1e6, 0.50 / 1e6
SETS = {"dev": ["A1", "A2", "A3", "A4", "A5", "A6", "B1", "B2", "B3", "B4"],
        "final": ["C1", "C2", "C3", "C4", "D1", "D2", "D3", "D4", "E1", "E2", "E3", "E4"]}


def seq(uid):
    return int(uid.split("-u")[1])


def lines_of(m):
    return [{"seq": i + 1, "speaker": u.get("speaker") or "", "text": u["text"]}
            for i, u in enumerate(json.loads(l) for l in open(SYN / f"{m}.script.jsonl", encoding="utf-8"))]


def board_of(m):
    b = json.load(open(BOARDS / f"{m}.json", encoding="utf-8"))
    return b.get("payload", b)


class CachedLLM:
    def __init__(self, meeting, sample, llm=None, estimate=False):
        self.meeting, self.sample, self.llm, self.estimate = meeting, sample, llm, estimate
        self.new_calls = self.new_in = self.new_out = self.cached = 0

    def generate(self, system, user, timeout_s):
        key = hashlib.sha256((system + "\n\n" + user).encode()).hexdigest()[:16]
        p = CACHE / self.meeting / f"{key}.s{self.sample}.json"
        if p.exists():
            self.cached += 1
            return type("R", (), {"text": json.load(open(p, encoding="utf-8"))["text"]})()
        if self.estimate:
            import tiktoken
            enc = tiktoken.get_encoding("o200k_base")
            self.new_calls += 1
            self.new_in += len(enc.encode(system)) + len(enc.encode(user))
            return type("R", (), {"text": '{"todos": []}'})()
        r = self.llm.generate(system, user, timeout_s)
        tin, tout = getattr(r, "input_tokens", None) or 0, getattr(r, "output_tokens", None) or 0
        self.new_calls += 1
        self.new_in += tin
        self.new_out += tout
        p.parent.mkdir(parents=True, exist_ok=True)
        json.dump({"meeting": self.meeting, "sample": self.sample, "prompt": PROMPT_VERSION, "system": system, "user": user,
                   "text": r.text, "input_tokens": tin, "output_tokens": tout}, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        return r


def score(m, found, board):
    """라벨 할 일 재현(보드만 / 보드+찾음)과 찾은 할 일 하나하나의 판정."""
    lab = json.load(open(SYN / f"{m}.labels.json", encoding="utf-8"))
    items = {a["id"]: {"ev": {seq(e) for e in a["evidence"]}, "owner": a.get("owner") or "", "due": a.get("due")} for a in lab["action_items"]}
    decisions = {d["id"]: {seq(u) for k in ("proposal", "agree", "confirm") for u in (d["evidence"].get(k) or [])}
                 if isinstance(d.get("evidence"), dict) else {seq(u) for u in d.get("evidence") or []} for d in lab["decisions"]}
    non = {n["id"]: {seq(u) for u in n["utterances"]} for n in lab["non_items"]}
    btodo_ev = [set(t.get("evidenceSeqs") or []) for a in board.get("agendas") or [] for t in a.get("todos") or []]
    on_board = {i for i, it in items.items() if any(it["ev"] & e for e in btodo_ev)}
    judged, got = [], set()
    for f in found:
        ev = set(f["evidenceSeqs"])
        hit = [i for i, it in items.items() if it["ev"] & ev]
        if hit and any(i not in on_board for i in hit):
            i = next(i for i in hit if i not in on_board)
            it = items[i]
            got.add(i)
            judged.append({**f, "verdict": "맞음", "item": i, "ownerOk": (f["owner"] or "") == it["owner"],
                           "dueOk": bool(f["due"]) == bool(it["due"]), "labelOwner": it["owner"], "labelDue": it["due"]})
        elif hit:
            judged.append({**f, "verdict": "겹침", "item": hit[0]})
        else:
            why = [k for k, v in decisions.items() if v & ev] + [k for k, v in non.items() if v & ev]
            judged.append({**f, "verdict": "틀림", "labels": why})
    return {"items": len(items), "board": len(on_board), "boardPlus": len(on_board | got), "missed": sorted(set(items) - on_board - got),
            "found": judged}


def run(set_name, samples, estimate=False):
    llm = None
    if not estimate:
        from wherewe.team_api import make_llm
        llm, _ = make_llm(RAG_LLM_PROVIDER="openai")
    out, cost = {}, {"calls": 0, "in": 0, "out": 0, "cached": 0}
    for s in samples:
        tot = {"items": 0, "board": 0, "boardPlus": 0, "맞음": 0, "겹침": 0, "틀림": 0, "ownerOk": 0, "dueOk": 0, "dropped": 0, "proposed": 0}
        rows = {}
        for m in SETS[set_name]:
            lines, board = lines_of(m), board_of(m)
            c = CachedLLM(m, s, llm, estimate)
            res = find_gap_todos(c, lines, board, timeout_s=60.0)
            for k, v in (("calls", c.new_calls), ("in", c.new_in), ("out", c.new_out), ("cached", c.cached)):
                cost[k] += v
            sc = score(m, res["todos"], board)
            rows[m] = {**sc, "dropped": res["dropped"], "proposed": res["proposed"]}
            tot["items"] += sc["items"]; tot["board"] += sc["board"]; tot["boardPlus"] += sc["boardPlus"]
            tot["dropped"] += len(res["dropped"]); tot["proposed"] += res["proposed"]
            for f in sc["found"]:
                tot[f["verdict"]] += 1
                if f["verdict"] == "맞음":
                    tot["ownerOk"] += f["ownerOk"]; tot["dueOk"] += f["dueOk"]
        out[f"s{s}"] = {"total": tot, "meetings": rows}
        if not estimate:
            print(f"[{set_name} 표본{s} {PROMPT_VERSION}] 라벨 할 일 보드 {tot['board']} → 보드+찾음 {tot['boardPlus']} / {tot['items']}, "
                  f"찾음 맞음 {tot['맞음']} · 겹침 {tot['겹침']} · 틀림 {tot['틀림']} (모델 제안 {tot['proposed']}, 코드가 뺌 {tot['dropped']}), "
                  f"맞은 것 담당 맞음 {tot['ownerOk']} · 기한 유무 맞음 {tot['dueOk']}")
    usd = cost["in"] * PRICE_IN + cost["out"] * PRICE_OUT
    if estimate:
        print(f"새 호출 {cost['calls']}번, 입력 {cost['in']} 토큰 (출력은 호출당 300~600 으로 어림하면 "
              f"${cost['in'] * PRICE_IN + cost['calls'] * 300 * PRICE_OUT:.4f}~${cost['in'] * PRICE_IN + cost['calls'] * 600 * PRICE_OUT:.4f}), 캐시 {cost['cached']}번")
        return
    print(f"새 호출 {cost['calls']}번 (입력 {cost['in']} / 출력 {cost['out']} 토큰, ${usd:.4f}), 캐시 {cost['cached']}번")
    RESULTS.mkdir(parents=True, exist_ok=True)
    dst = RESULTS / f"{set_name}.{PROMPT_VERSION}.json"
    json.dump({"set": set_name, "prompt": PROMPT_VERSION, "samples": out, "newCost": {**cost, "usd": round(usd, 5)}},
              open(dst, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("저장:", dst.relative_to(ROOT))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("set", choices=list(SETS))
    ap.add_argument("--samples", type=int, nargs="+", default=[0])
    ap.add_argument("--estimate", action="store_true")
    a = ap.parse_args()
    run(a.set, a.samples, a.estimate)
