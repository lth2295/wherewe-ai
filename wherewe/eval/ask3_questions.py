"""세 칸 답변 새 최종 질문 초안 (기준: wherewe/docs/ASK_QUALITY_3.md 2절, 먼저 커밋).

  python -m wherewe.eval.ask3_questions --dry      # 모델 안 부름. 회의마다 입력 길이만 (비용 어림)
  python -m wherewe.eval.ask3_questions --draft    # 회의 12개 × 한 번. 원문은 cache/ask3_draft.json (다시 돌리면 0원)
  python -m wherewe.eval.ask3_questions --check    # 모델 안 부름. 초안을 코드로 확인하고 questions_ask3.json 을 쓴다

초안은 사용자가 검토·확정(status: confirmed)하기 전까지 어떤 답변 모델에도 돌리지 않는다.
"""
import argparse, hashlib, json, pathlib, re, sys
from collections import Counter

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
SYN = ROOT / "wherewe/data/synthetic"
CACHE = ROOT / "wherewe/eval/cache/ask3_draft.json"
OUT = SYN / "questions_ask3.json"
PRICE_IN, PRICE_OUT = 0.10, 0.50
SERIES = {"C": ["C1", "C2", "C3", "C4"], "D": ["D1", "D2", "D3", "D4"], "E": ["E1", "E2", "E3", "E4"]}
RETR = {"C": "questions_retrieval_v3.json", "D": "questions_retrieval_v4.json", "E": "questions_retrieval_v5.json"}
# 회의마다 만들 수 (문서 2절 표: in_meeting 15 · past_minutes 9 · both 11 · none 8 = 43)
QUOTA = {m: {"in_meeting": 2, "none": 1} for m in ("C1", "D1", "E1")}
for m in ("C2", "C3", "C4", "D2", "D3", "D4", "E2", "E3", "E4"):
    QUOTA[m] = {"in_meeting": 1, "past_minutes": 1, "both": 1}
for m in ("D2", "E3"):                        # 다시 꺼낸 제안·바꾼 결정이 많은 회의
    QUOTA[m]["both"] += 1
for m in ("C3", "C4", "D3", "E2", "E4"):
    QUOTA[m]["none"] = 1

SYSTEM = """너는 회의 도우미 평가용 질문을 만드는 사람이다. 가상 회의 하나와, 같은 모임의 앞선 회의 기록을 받는다.
회의가 끝난 직후(마지막 발언 뒤) 참석자가 도우미에게 물을 법한 질문을 만든다. 말투는 동료에게 묻는 짧은 반말 구어체.

질문 종류
- in_meeting: 이번 회의 발언만으로 답한다.
- past_minutes: 앞선 회의 기록만으로 답한다. 이번 회의에서 다시 다루지 않은 항목을 고른다.
- both: 이번 회의와 앞선 회의 기록이 둘 다 있어야 답이 완성된다 (바뀐 결정, 이어진 할 일, 다시 꺼낸 제안, 앞서 정한 것과의 관계).
- none: 이번 회의와 앞선 회의 기록 어디에도 답이 없다. 회의에 나온 낱말이나 비슷한 주제를 써서 있을 법하게 묻는다.

질문 모양(shape): reason(왜·무슨 사정), list(여러 개를 묻기), owner_due(누가·언제까지), value(값·선택·상태). 한 회의 안에서 겹치지 않게 섞는다.

규칙
- 발언 앞 괄호의 이름은 화자다. 도우미는 화자를 보지 못한다. "제가 할게요"처럼 화자로만 알 수 있는 담당은 묻지 않는다.
  owner_due 질문은 담당 이름이 근거 발언 글 안에 나오는 것만 묻는다.
- 정답 요약(gold_answer)은 핵심 값만 한두 문장. 앞선 회의 내용이면 뒤에 (회의 날짜)를 붙인다. none 은 "회의에서 나오지 않았어요".
- 근거: gold_items 에는 라벨의 항목 번호(DC05, TC10 같은 결정·할 일 번호, CC02 같은 충돌 번호)를, gold_lines 에는 이번 회의 발언 번호(C3-u012)를 적는다. 답에 꼭 필요한 것만.
- boxes: 도우미 답의 두 칸(meeting = 이번 회의, past = 앞선 회의 기록)마다
  required = 답에 그 자료가 꼭 필요하다 / allowed = 답에 필요하진 않지만 그 자료에도 같은 항목이 나와 써도 틀리지 않다 / forbidden = 그 자료에 같은 항목이 없다.
  allowed 를 고르면 note 에 그 자료의 어디에 같은 항목이 나오는지 적는다. none 은 둘 다 forbidden.
- [피할 질문] 목록과 같은 뜻의 질문은 만들지 않는다.
- 회의 자료에 없는 사실을 지어내지 않는다.

JSON 하나만 쓴다.
{"questions": [{"type": "...", "shape": "...", "question": "...", "gold_answer": "...", "gold_items": ["..."], "gold_lines": ["..."],
  "boxes": {"meeting": "...", "past": "..."}, "not_found": false, "note": "..."}]}"""


def lines_of(m):
    rows = [json.loads(l) for l in open(SYN / f"{m}.script.jsonl", encoding="utf-8") if '"speaker"' in l]
    return [{"uid": r["id"], "seq": i + 1, "speaker": r["speaker"], "text": r["text"]} for i, r in enumerate(rows)]


def labels(m):
    return json.load(open(SYN / f"{m}.labels.json", encoding="utf-8"))


def date_of(m):
    return labels(m)["meeting"]["date"]


def label_brief(m):
    lab = labels(m)
    keep = {k: lab.get(k) for k in ("decisions", "action_items", "carry_in")}
    keep["conflicts"] = lab["plants"].get("conflict", [])
    keep["non_items"] = lab.get("non_items", [])
    return json.dumps(keep, ensure_ascii=False)


def user_text(m):
    s = m[0]
    earlier = SERIES[s][:SERIES[s].index(m)]
    q = QUOTA[m]
    parts = [f"[이번 회의] {m} ({date_of(m)}, 주제: {labels(m)['meeting']['topic']})"]
    parts += [f"{u['uid']} ({u['speaker']}) {u['text']}" for u in lines_of(m)]
    parts.append(f"[이번 회의 라벨] {label_brief(m)}")
    for e in earlier:
        mins = json.load(open(SYN / "minutes" / f"{e}.minutes.json", encoding="utf-8"))
        parts.append(f"[앞선 회의 {e} ({date_of(e)}) 확정 회의록]\n" + "\n".join(f"## {x['title']}\n{x['content']}" for x in mins["sections"]))
        parts.append(f"[앞선 회의 {e} 라벨] {label_brief(e)}")
    if not earlier:
        parts.append("[앞선 회의] 없음 (모임의 첫 회의)")
    avoid = [x["question"] for x in json.load(open(SYN / RETR[s], encoding="utf-8"))["questions"]]
    parts.append("[피할 질문]\n" + "\n".join(f"- {x}" for x in avoid))
    parts.append("[만들 수] " + ", ".join(f"{k} {v}개" for k, v in q.items()) + ". 정확히 이 수만큼.")
    return "\n".join(parts)


def draft(dry):
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    llm = None
    if not dry:
        from wherewe.team_api import make_llm
        llm, _ = make_llm(RAG_LLM_PROVIDER="openai")
    spent = [0, 0, 0]
    for s in SERIES.values():
        for m in s:
            u = user_text(m)
            k = hashlib.sha256(f"0\n{SYSTEM}\n{u}".encode()).hexdigest()[:24]
            if dry:
                print(f"{m}: 시스템 {len(SYSTEM)}자 + 입력 {len(u)}자, 캐시 {'있음' if k in cache else '없음'}")
                continue
            if k not in cache:
                r = llm.generate(SYSTEM, u, 120.0)
                cache[k] = {"meeting": m, "text": r.text, "in": r.input_tokens or 0, "out": r.output_tokens or 0}
                spent[0] += 1; spent[1] += cache[k]["in"]; spent[2] += cache[k]["out"]
                CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
                print(f"{m} 끝 (입력 {cache[k]['in']} · 출력 {cache[k]['out']})", flush=True)
    if not dry:
        print(f"새 호출 {spent[0]}번, 입력 {spent[1]} · 출력 {spent[2]} 토큰, ${spent[1] / 1e6 * PRICE_IN + spent[2] / 1e6 * PRICE_OUT:.4f}")


def _flat(ev):
    return [u for v in ev.values() for u in v] if isinstance(ev, dict) else list(ev or [])


def item_evidence(m):
    lab = labels(m)
    out = {}
    for d in lab["decisions"] + lab["action_items"]:
        out[d["id"]] = _flat(d["evidence"])
    for c in lab.get("carry_in", []):
        out.setdefault(c["item"], [])
        out[c["item"]] = out[c["item"]] + [u for u in _flat(c["evidence"]) if u not in out[c["item"]]]
    for c in lab["plants"].get("conflict", []):
        out[c["id"]] = list(c["utterances"])
    return out


def _bigrams(t):
    t = re.sub(r"\s", "", t)
    return {t[i:i + 2] for i in range(len(t) - 1)}


def check():
    from wherewe.agents.agent1 import _parse
    cache = json.loads(CACHE.read_text(encoding="utf-8"))
    by_m = {v["meeting"]: v["text"] for v in cache.values()}
    qs, warn = [], []
    n = 0
    for s, ms in SERIES.items():
        avoid = [x["question"] for x in json.load(open(SYN / RETR[s], encoding="utf-8"))["questions"]]
        for m in ms:
            earlier = ms[:ms.index(m)]
            ev = {e: item_evidence(e) for e in earlier + [m]}
            here = {u["uid"]: u for u in lines_of(m)}
            got = (_parse(by_m.get(m, "")) or {}).get("questions") or []
            c = Counter(q.get("type") for q in got)
            if dict(c) != QUOTA[m]:
                warn.append(f"{m}: 종류 수 {dict(c)} ≠ {QUOTA[m]}")
            for q in got:
                n += 1
                qid = f"N{n:02d}"
                items = q.get("gold_items") or []
                gl = q.get("gold_lines") or []
                bad_items = [i for i in items if not any(i in ev[e] for e in ev)]
                bad_lines = [u for u in gl if u not in here]
                gold_ev = list(dict.fromkeys(gl + [u for i in items for e in ev for u in ev[e].get(i, [])]))
                w = []
                if bad_items: w.append(f"없는 항목 {bad_items}")
                if bad_lines: w.append(f"이번 회의에 없는 줄 {bad_lines}")
                bx = q.get("boxes") or {}
                need = {"in_meeting": ("required", None), "past_minutes": (None, "required"), "both": ("required", "required"),
                        "none": ("forbidden", "forbidden")}.get(q.get("type"))
                if need is None:
                    w.append(f"모르는 종류 {q.get('type')}")
                else:
                    for box, want in zip(("meeting", "past"), need):
                        if want and bx.get(box) != want: w.append(f"{box} 칸이 {bx.get(box)} (종류상 {want})")
                        if bx.get(box) not in ("required", "allowed", "forbidden"): w.append(f"{box} 칸 값 {bx.get(box)}")
                if not earlier and bx.get("past") != "forbidden": w.append("첫 회의인데 past 칸이 forbidden 아님")
                if any(v == "allowed" for v in bx.values()) and not (q.get("note") or "").strip(): w.append("allowed 인데 note 없음")
                if q.get("type") != "none" and not gold_ev: w.append("근거 없음")
                if q.get("type") == "none" and (gold_ev or not q.get("not_found")): w.append("none 인데 근거가 있거나 not_found 아님")
                sim = max(((len(_bigrams(q.get("question", "")) & _bigrams(a)) / max(1, len(_bigrams(q.get("question", "")) | _bigrams(a))), a) for a in avoid), default=(0, ""))
                if sim[0] >= 0.5: w.append(f"검색 질문과 비슷함 {sim[0]:.2f}: {sim[1]}")
                if q.get("shape") == "owner_due":
                    txt = " ".join(here[u]["text"] for u in gl if u in here)
                    names = {here[u]["speaker"] for u in here}
                    if not any(nm in txt for nm in names) and not any(i.startswith("T") and labels_owner(ev, i) for i in items):
                        w.append("담당 이름이 근거 발언 글에 없음")
                qs.append({"id": qid, "series": s, "asked_in": m, "asked_after": list(here)[-1], "type": q.get("type"),
                           "shape": q.get("shape"), "question": q.get("question"), "gold_answer": q.get("gold_answer"),
                           "gold_items": items, "gold_evidence": gold_ev, "boxes": bx, "not_found": bool(q.get("not_found")),
                           "note": q.get("note", ""), "check": w})
                if w:
                    warn.append(f"{qid} ({m}) {'; '.join(w)}")
    c = Counter(q["type"] for q in qs)
    sh = Counter(q["shape"] for q in qs)
    OUT.write_text(json.dumps({"status": "draft_unconfirmed", "confirmed_by": None, "confirmed_at": None,
                               "note": "LLM 초안 → 사람 검토·확정. 기준 wherewe/docs/ASK_QUALITY_3.md. 질문 시점은 회의 마지막 줄 뒤",
                               "counts": dict(c), "shapes": dict(sh), "questions": qs}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"질문 {len(qs)}개 {dict(c)} 모양 {dict(sh)} → {OUT}")
    print("확인할 것:" if warn else "확인할 것 없음")
    for x in warn:
        print(" -", x)


def labels_owner(ev, item):
    """할 일 라벨의 담당 이름이 그 할 일 근거 발언 글에 나오는가 (앞선 회의 항목은 회의록에 이름이 적혀 있으므로 참)."""
    for m in ev:
        for t in labels(m)["action_items"]:
            if t["id"] == item:
                if t.get("owner") is None:
                    return True
                txt = " ".join(u["text"] for u in lines_of(m) if u["uid"] in set(_flat(t["evidence"])))
                return t["owner"] in txt or m != list(ev)[-1]
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--draft", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    if a.dry or a.draft:
        draft(a.dry)
    if a.check:
        check()


if __name__ == "__main__":
    main()
