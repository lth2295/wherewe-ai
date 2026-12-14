"""서버에서 회의 RAG 쓰기 (wherewe/meeting_rag/serve.py) 시험. 실제 Postgres 가 필요하다.
임베딩·LLM 은 가짜를 끼운다 (돈·모델 다운로드 없음). 준비·실행은 test_ask_real.py 와 같다.
시험 DB 의 평가용 색인(작업공간 101~)은 건드리지 않는다. 이 시험은 작업공간 1 과 회의록 문서 번호 990001~ 만 쓴다.
실행: python -m pytest wherewe/tests/test_meeting_rag_server.py   또는   python wherewe/tests/test_meeting_rag_server.py
"""
import hashlib, json, math, pathlib, re, sys
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from wherewe.db.db import database_url, connect


def _guard():
    def stop(msg, code):
        if __name__ == "__main__":
            print(msg); sys.exit(code)
        import pytest
        if code == 0:
            pytest.skip(msg, allow_module_level=True)
        raise RuntimeError(msg)
    url = database_url(test=True)
    if not url:
        stop("건너뜀: WHEREWE_TEST_DATABASE_URL (또는 RAG_TEST_DATABASE_URL) 이 없음", 0)
    from psycopg.conninfo import conninfo_to_dict
    name = conninfo_to_dict(url).get("dbname", "")
    if not name.endswith("test"):
        stop(f"중단: 시험 DB 이름은 test 로 끝나야 함 (지금 {name!r})", 2)
    return url


URL = _guard()

from wherewe.db.migrate import migrate
from wherewe.api import store
from wherewe.api.real_ai import RealAI
from wherewe.meeting_rag import links, rewrite
from wherewe.meeting_rag.serve import V5, MeetingRagSearch, minutes_from_chunks
from wherewe.team_api import Reply

WS, DOC0 = 1, 990001
conn = connect(URL)
migrate(conn)
conn.execute("TRUNCATE wherewe_meetings, wherewe_agent_runs, wherewe_answers RESTART IDENTITY CASCADE")
conn.execute("DELETE FROM wherewe_rag_units WHERE workspace_id = %s", (WS,))     # 연결은 단위를 지우면 같이 지워진다
conn.execute("DELETE FROM rag_documents WHERE source_type = 'minutes' AND doc_id >= %s", (DOC0,))


class FakeEmb:
    """글자 두 개 묶음을 384칸에 흩어 담는 가짜 임베딩. 같은 낱말이 많을수록 가깝다."""
    model_id = "fake-emb@0"

    def _v(self, text):
        v = [0.0] * 384
        for w in re.findall(r"[0-9A-Za-z가-힣]+", text):
            for g in ([w] if len(w) == 1 else [w[i:i + 2] for i in range(len(w) - 1)]):
                v[int(hashlib.md5(g.encode()).hexdigest(), 16) % 384] += 1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def embed_passages(self, texts):
        return [self._v(t) for t in texts]

    def embed_query(self, text):
        return self._v(text)


class RoleLLM:
    """지시문을 보고 역할별로 정해 둔 답을 돌려준다. 부른 역할을 센다. boom 에 넣은 역할은 오류를 낸다."""
    name = model = "fake-llm"

    def __init__(self, answers, boom=()):
        self.answers, self.boom, self.seen = answers, set(boom), []

    def generate(self, system, user, timeout_s):
        role = {links.READ_SYSTEM: "reader", links.REPORT_SYSTEM: "reports", links.SUPERSEDE_SYSTEM: "supersede",
                links.ALIAS_SYSTEM: "aliases", rewrite.READ_SYSTEM: "query"}.get(system, "answer")
        self.seen.append(role)
        if role in self.boom:
            raise TimeoutError("가짜 시간 초과")
        a = self.answers.get(role, {})
        return Reply(json.dumps(a(user) if callable(a) else a, ensure_ascii=False), input_tokens=100, output_tokens=10)


def add_minutes(doc_id, title, started, sections, status="ready", version="v1"):
    conn.execute("INSERT INTO rag_documents (doc_id, doc_version, workspace_id, source_type, title, status, chunk_count, "
                 "meeting_started_at) VALUES (%s,%s,%s,'minutes',%s,%s,0,%s) ON CONFLICT (source_type, doc_id) DO UPDATE SET "
                 "doc_version = EXCLUDED.doc_version, status = EXCLUDED.status",
                 (doc_id, version, WS, title, status, started))
    conn.execute("DELETE FROM rag_chunks WHERE source_type = 'minutes' AND doc_id = %s", (doc_id,))
    zero = "[" + ",".join(["0"] * 384) + "]"
    i = 0
    for heading, lines in sections:
        for ln in lines:
            conn.execute("INSERT INTO rag_chunks (source_type, doc_id, doc_version, workspace_id, chunk_index, content, location, "
                         "token_count, embedding) VALUES ('minutes',%s,%s,%s,%s,%s,%s,1,%s::vector)",
                         (doc_id, version, WS, i, ln, json.dumps({"type": "section", "heading": heading, "label": heading}), zero))
            i += 1


def add_meeting(title, day, doc_id, lines):
    m = store.create_meeting(conn, title, "카페", day)
    store.add_utterances(conn, m["id"], [{"seq": i, "text": t, "speaker": s, "startMs": None, "endMs": None}
                                         for i, (s, t) in enumerate(lines, 1)])
    if doc_id:
        store.set_minutes_doc(conn, m["id"], doc_id)
    return m["id"]


# ---------- 회의 셋: 1·2 는 지난 회의, 3 은 지금 회의 ----------
add_minutes(DOC0, "겨울 준비 회의록", "2026-10-05 09:00:00", [
    ("머리글", ["카페 회의록"]),
    ("회의 개요", ["주제: 겨울 시즌 준비"]),
    ("결정 사항", ["겨울 음료는 한 잔에 6천 원으로 한다", "평일 마감은 밤 9시로 당긴다"]),
    ("할 일", ["뱅쇼 레시피 시험 (가람, 2026-10-09)"]),
])
m1 = add_meeting("겨울 준비", date(2026, 10, 5), DOC0, [
    ("지훈", "겨울 음료 가격을 정해요"), ("가람", "라떼가 5천5백 원이라 한정 메뉴는 조금 위면 돼요"),
    ("지훈", "겨울 음료는 한 잔에 6천 원으로 해요"), ("지훈", "평일 마감은 밤 9시로 당길게요"),
])
add_minutes(DOC0 + 1, "시음 회의록", "2026-10-12 09:00:00", [
    ("회의 개요", ["주제: 뱅쇼 시음"]),
    ("결정 사항", ["겨울 음료 가격은 6천5백 원으로 바꾼다"]),
])
m2 = add_meeting("뱅쇼 시음", date(2026, 10, 12), DOC0 + 1, [
    ("가람", "뱅쇼 레시피 두 가지로 시험해 봤어요"), ("가람", "재료비가 비싸서 6천 원이면 남는 게 거의 없어요"),
    ("지훈", "겨울 음료 가격은 6천5백 원으로 바꿀게요"),
])
add_minutes(DOC0 + 2, "아직 넣는 중", "2026-10-19 09:00:00", [("결정 사항", ["크로플을 넣는다"])], status="processing")
m_proc = add_meeting("디저트", date(2026, 10, 19), DOC0 + 2, [("윤서", "크로플을 넣으면 같이 사 가실 거예요")])
m3 = add_meeting("마무리", date(2026, 10, 26), None, [("소연", "겨울 음료 가격이 지금 얼마죠?")])

# 회의록 조각 → 칸
ver, mins, started = minutes_from_chunks(conn, WS, DOC0)
assert ver == "v1" and started == date(2026, 10, 5)
assert [s["title"] for s in mins["sections"]] == ["회의 개요", "결정 사항", "할 일"], "머리글은 칸으로 만들지 않음"
assert mins["sections"][1]["content"] == "겨울 음료는 한 잔에 6천 원으로 한다\n평일 마감은 밤 9시로 당긴다"
assert minutes_from_chunks(conn, WS, DOC0 + 2) is None, "ready 가 아니면 쓰지 않음"
assert minutes_from_chunks(conn, WS, 123456789) is None

# 평가기의 own-v5·own-v6 와 같은 설정 (서버 기본은 v6, docs/SERIES_F_EVAL.md 3-2)
from wherewe.eval.retrieval_eval import RETRIEVERS                                     # noqa: E402
from wherewe.meeting_rag.index import Config                                         # noqa: E402
from wherewe.meeting_rag.serve import V6                                             # noqa: E402
assert Config(**RETRIEVERS["own-v5"].cfg_kwargs) == V5 and RETRIEVERS["own-v5"].rewrite
assert Config(**RETRIEVERS["own-v6"].cfg_kwargs) == V6 and RETRIEVERS["own-v6"].rewrite


def answers():
    def reader(user):                                   # 첫 회의: d1(6천 원)의 이유는 u2. 둘째 회의: d1(6천5백 원)의 이유는 u2
        return {"reasons": [{"decision": "d1", "utterances": ["u2"]}], "topics": []}

    def reports(user):                                  # 지난 할 일 t1(뱅쇼 레시피)을 이번 회의 u1 이 끝냈다고 보고
        return {"links": [{"todo": "t1", "utterances": ["u1"], "status": "done"}]}

    def supersede(user):                                # 이번 d1(6천5백 원)이 지난 p1(6천 원)을 바꿈
        return {"replaces": [{"new": "d1", "old": "p1"}]}
    def aliases(user):                                  # (v6) 둘째 회의 결정(6천5백 원)에만 다른 이름 하나.
        # 가짜 임베딩은 글자 두 개 묶음을 해시로 담아, "시즌 음료 값"은 아래 이유 질문과 칸이 우연히 겹쳐 순위를 바꾼다. 겹치지 않는 말을 쓴다
        return {"aliases": [{"item": "i1", "names": ["핫음료 단가"]}] if "6천5백" in user else []}
    return {"reader": reader, "reports": reports, "supersede": supersede, "aliases": aliases,
            "query": {"type": "progress", "past": False, "rewrites": ["겨울 음료 값"]}}


llm = RoleLLM(answers())
team_calls = []


def team(ws, docs, query, k):
    team_calls.append(query)
    return [{"doc": docs[0]["docId"], "title": "팀", "text": "팀 조각", "score": 0.5}]


s = MeetingRagSearch(conn=conn, emb=FakeEmb(), llm=llm, timeout_s=5, fallback=team)
docs = store.earlier_minutes(conn, m3)
assert [d["id"] for d in docs] == [m1, m2, m_proc]

hits = s(WS, docs, "겨울 음료 가격은 결국 얼마로 됐어?", 5)
assert hits.info["via"] == "meeting" and hits.info["meetings"] == 2 and hits.info["indexed"] == 2, hits.info
assert sorted(llm.seen) == ["aliases", "aliases", "query", "reader", "reader", "reports", "supersede"], llm.seen
assert hits.info["llmCalls"] == 7 and hits.info["inputTokens"] == 700 and hits.info["outputTokens"] == 70
emb_texts = [r[0] for r in conn.execute("SELECT embed_text FROM wherewe_rag_units WHERE workspace_id = %s AND kind = 'decision' "
                                         "AND embed_text LIKE '%%(다른 말: 핫음료 단가)'", (WS,)).fetchall()]
shown = conn.execute("SELECT count(*) FROM wherewe_rag_units WHERE workspace_id = %s AND text LIKE '%%다른 말%%'", (WS,)).fetchone()[0]
assert len(emb_texts) == 1 and "6천5백" in emb_texts[0] and shown == 0, ("다른 이름은 받은 결정의 임베딩 글에만", emb_texts, shown)
assert all(h["doc"] in (DOC0, DOC0 + 1) for h in hits), "처리 중인 회의록은 찾지 않음"
texts = [h["text"] for h in hits]                   # 가짜 임베딩이라 순위 자체는 보지 않고, 바뀜 연결이 만든 앞뒤만 본다
new_i, old_i = texts.index("[10월 12일 회의] 결정: 겨울 음료 가격은 6천5백 원으로 바꾼다"), texts.index("[10월 5일 회의] 결정: 겨울 음료는 한 잔에 6천 원으로 한다")
assert new_i < old_i, texts                         # 바꾼 결정은 옛 결정 앞 (바로 앞에 두되 이미 더 높으면 그대로, index._put_before)
assert hits[new_i]["title"] == "뱅쇼 시음 (10월 12일)" and hits[new_i]["doc"] == DOC0 + 1
n_links = dict(conn.execute("SELECT kind, count(*) FROM wherewe_rag_links WHERE workspace_id = %s GROUP BY kind", (WS,)).fetchall())
assert n_links == {"reason": 2, "report": 1, "supersede": 1}, n_links
state = conn.execute("SELECT meeting_id, doc_version, utterances FROM wherewe_rag_index_state ORDER BY meeting_id").fetchall()
assert state == [(m1, "v1", 4), (m2, "v1", 3)]

# 두 번째 검색: 바뀐 것이 없으면 색인 LLM 을 다시 부르지 않는다. 질문 읽기만 1번
llm.seen.clear()
llm.answers["query"] = {"type": "reason", "past": False, "rewrites": []}
hits = s(WS, docs, "6천 원으로 정한 건 왜야?", 5)
assert llm.seen == ["query"] and hits.info["indexed"] == 0 and hits.info["llmCalls"] == 1
assert hits[0]["kind"] == "talk" and "한정 메뉴는 조금 위면" in hits[0]["text"], "이유 질문이면 이은 이유 발언이 맨 위 (v5)"

# 발언이 늘면 그 회의만 다시 색인하고, 그 회의로 들어가는 연결만 다시 만든다
store.add_utterances(conn, m2, [{"seq": 4, "text": "근처 카페들도 6천5백 원 정도 받더라고요", "speaker": "소연",
                                 "startMs": None, "endMs": None}])
llm.seen.clear()
hits = s(WS, docs, "가격 바꾼 이유", 5)
assert hits.info["indexed"] == 1 and sorted(llm.seen) == ["aliases", "query", "reader", "reports"], llm.seen   # 결정이 그대로라 바뀜 잇기는 같은 입력 → 메모리 캐시. 다른 이름은 발언이 입력이라 다시
n_links = dict(conn.execute("SELECT kind, count(*) FROM wherewe_rag_links WHERE workspace_id = %s GROUP BY kind", (WS,)).fetchall())
assert n_links == {"reason": 2, "report": 1, "supersede": 1}, n_links
assert conn.execute("SELECT utterances FROM wherewe_rag_index_state WHERE meeting_id = %s", (m2,)).fetchone()[0] == 4

# 처리 중이던 회의록이 ready 가 되면 다음 검색에서 그 회의를 더한다
conn.execute("UPDATE rag_documents SET status = 'ready' WHERE source_type = 'minutes' AND doc_id = %s", (DOC0 + 2,))
llm.seen.clear()
hits = s(WS, docs, "디저트는 뭘 넣기로 했어?", 5)
assert hits.info["meetings"] == 3 and hits.info["indexed"] == 1
assert any(h["doc"] == DOC0 + 2 for h in hits)

# 질문 읽기가 실패하면 규칙만으로 읽는다
bad = MeetingRagSearch(conn=conn, emb=FakeEmb(), llm=RoleLLM(answers(), boom={"query"}), timeout_s=5, fallback=team)
hits = bad(WS, docs, "겨울 음료 가격", 5)
assert hits.info["via"] == "meeting" and hits.info["readError"] == "TimeoutError" and len(hits) > 0

# 색인 LLM 이 실패하면 팀 RAG 로 찾고, 기록을 남기지 않아 다음 검색 때 다시 색인한다
conn.execute("UPDATE rag_documents SET doc_version = 'v2' WHERE source_type = 'minutes' AND doc_id = %s", (DOC0,))
conn.execute("UPDATE rag_chunks SET doc_version = 'v2' WHERE source_type = 'minutes' AND doc_id = %s", (DOC0,))
boom = MeetingRagSearch(conn=conn, emb=FakeEmb(), llm=RoleLLM(answers(), boom={"reader"}), timeout_s=5, fallback=team)
hits = boom(WS, docs, "겨울 음료 가격", 5)
assert hits.info == {"via": "team", "fallbackFrom": "TimeoutError"} and team_calls == ["겨울 음료 가격"]
assert conn.execute("SELECT doc_version FROM wherewe_rag_index_state WHERE meeting_id = %s", (m1,)).fetchone()[0] == "v1"
llm.seen.clear()
hits = s(WS, docs, "겨울 음료 가격", 5)
assert hits.info["via"] == "meeting" and hits.info["indexed"] == 1
assert conn.execute("SELECT doc_version FROM wherewe_rag_index_state WHERE meeting_id = %s", (m1,)).fetchone()[0] == "v2"

# fallback 이 없으면 오류를 그대로 올린다 (RealAI 가 "검색 실패"로 남긴다)
conn.execute("UPDATE rag_documents SET doc_version = 'v3' WHERE source_type = 'minutes' AND doc_id = %s", (DOC0,))
conn.execute("UPDATE rag_chunks SET doc_version = 'v3' WHERE source_type = 'minutes' AND doc_id = %s", (DOC0,))
try:
    MeetingRagSearch(conn=conn, emb=FakeEmb(), llm=RoleLLM(answers(), boom={"reader"}), timeout_s=5)(WS, docs, "가격", 5)
    raise AssertionError("오류가 올라와야 함")
except TimeoutError:
    pass

# 세 칸 답변: 회의 RAG 결과를 [지N] 으로 받고, 검색이 쓴 LLM 도 실행 기록에 더한다
def answer(user):                                       # 받은 [지1] 을 근거로 댄다 (숫자 없는 글이라 근거 검사를 통과)
    assert "[지1] (" in user
    return {"meeting": None, "past": {"text": "지난 회의에서 가격을 정했어요", "cites": [1]}, "general": None}


llm2 = RoleLLM({**answers(), "answer": answer})
ms = MeetingRagSearch(conn=conn, emb=FakeEmb(), llm=llm2, timeout_s=5, fallback=team)
ai = RealAI(llm=llm2, timeout_s=5, search=team, ask_search=ms)
out = ai.ask(conn, "겨울 음료 가격은 결국 얼마로 됐어?", m3)
assert out["status"] == "answered", out
ans = store.get_answer(conn, out["answerId"])
assert ans["past"]["text"] == "지난 회의에서 가격을 정했어요"
tool = conn.execute("SELECT result FROM wherewe_tool_calls WHERE run_id = %s AND tool = 'search_past_minutes'", (out["runId"],)).fetchone()[0]
assert tool["via"] == "meeting" and tool["indexed"] == 1, tool          # v3 으로 바뀐 회의록 하나를 다시 색인
run = store.get_run(conn, out["runId"])
search_calls = tool["llmCalls"]
assert run["llm_calls"] == 1 + search_calls and run["input_tokens"] == 100 * (1 + search_calls), (run, tool)
assert "answer" in llm2.seen and team_calls == ["겨울 음료 가격"], "회의 RAG 가 됐으면 팀 검색은 부르지 않음"

conn.close()
print("ok: 서버 회의 RAG (색인 다시 쓰기·다시 하기·실패 대비·세 칸 답변 연결)")
