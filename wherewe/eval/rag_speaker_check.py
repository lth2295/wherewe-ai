"""회의 RAG 발언 화자 떼기 (docs/REAL_MEETING.md 8-7): 실제 회의 두 개 실행(개발 DB 회의 22·23)의 질문 ① 을
고치기 전 색인(그 실행에서 만든 것)과 고친 뒤 색인(새 코드로 회의 22 를 다시 색인)으로 찾고, 답을 표본 셋씩 받는다. 요금 발생 (승인 뒤).

  python -m wherewe.eval.rag_speaker_check     → wherewe/eval/results/rag_speaker_check.json
"""
import json
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "wherewe/eval/results/rag_speaker_check.json"
M1, M2, ASK_AFTER = 22, 23, 3
QUESTION = "지난 감사에서 상호대차 얘기 뭐가 나왔었지?"


def main():
    from wherewe.agents.answer3 import answer3
    from wherewe.api import store
    from wherewe.api.real_ai import _Counting
    from wherewe.api.real_ai import _board_brief
    from wherewe.db.db import connect
    from wherewe.meeting_rag.rewrite import QueryReader
    from wherewe.meeting_rag.index import search
    from wherewe.meeting_rag.serve import V6, MeetingRagSearch, SEARCH_K
    from wherewe.team_api import embedder, make_llm
    from wherewe.team_api import connect as team_connect

    base, _ = make_llm(RAG_LLM_PROVIDER="openai")
    llm = _Counting(base)
    llm.model = getattr(base, "model", None) or "openai"            # 질문 읽기 캐시 키에 쓴다
    tconn = team_connect(url=os.environ["RAG_DATABASE_URL"])
    emb = embedder(threads=2)
    with connect(os.environ["RAG_DATABASE_URL"]) as conn:
        docs = store.earlier_minutes(conn, M2)
        ws = store.get_meeting(conn, M2)["workspace_id"]
        lines = [{"seq": u["seq"], "text": u["text"]} for u in store.utterances(conn, M2, limit=100000) if u["seq"] <= ASK_AFTER]
        b = store.get_board(conn, M2, "agenda_board")
        brief = _board_brief(b["payload"]) if b else ""
    read = QueryReader(llm, 40.0, None, max_calls=None)(QUESTION)
    meta = {d["id"]: d for d in docs}

    def hits_of(found):
        return [{"doc": meta[f.meeting_id]["docId"], "title": meta[f.meeting_id]["title"], "text": f.text,
                 "score": round(f.score, 3), "kind": f.kind} for f in found]

    before = hits_of(search(tconn, emb, ws, [M1], QUESTION, SEARCH_K, V6, read.rewrites, read.flags)[:5])
    old_units = tconn.execute("SELECT count(*) FROM wherewe_rag_units WHERE meeting_id = %s AND kind = 'talk'", (M1,)).fetchone()[0]
    ms = MeetingRagSearch(conn=tconn, emb=emb, llm=llm, timeout_s=40.0, cfg=V6)
    after = list(ms(ws, docs, QUESTION, 5))                  # 단위 판(u6)이 바뀌어 회의 22 를 다시 색인한다
    new_units = tconn.execute("SELECT count(*) FROM wherewe_rag_units WHERE meeting_id = %s AND kind = 'talk'", (M1,)).fetchone()[0]
    rows = []
    for name, hits in (("고치기 전", before), ("고친 뒤", after)):
        for s in range(3):
            r = answer3(llm, QUESTION, brief, lines, hits, 40.0)
            past = (r.get("past") or {}).get("text", "")
            rows.append({"version": name, "sample": s, "past": past, "has2800": "2,800" in past or "2800" in past, "notes": r.get("notes")})
            print(name, s, "2,800 있음" if rows[-1]["has2800"] else "없음", "|", past[:160])
    cost = round(llm.input_tokens * 0.10 / 1e6 + llm.output_tokens * 0.50 / 1e6, 5)
    OUT.write_text(json.dumps({"question": QUESTION, "talkUnits": {"before": old_units, "after": new_units},
                               "hitsBefore": [h["text"] for h in before], "hitsAfter": [h["text"] for h in after],
                               "calls": llm.calls, "usd": cost, "rows": rows}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("발언 단위", old_units, "→", new_units, "| 호출", llm.calls, "비용", cost)
    print("고치기 전 상위 5:", [h["text"][-40:] for h in before])
    print("고친 뒤 상위 5:", [h["text"][-40:] for h in after])


if __name__ == "__main__":
    main()
