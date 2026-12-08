"""검색 평가 v4 최종 질문을 만든다 → wherewe/data/synthetic/questions_retrieval_v4.json

시리즈 D(v4 규칙을 고정한 뒤 만든 회의)만 묻는다. 전부 final. 기준: wherewe/docs/RETRIEVAL_EVAL_V4.md
문항 비율(미리 정함): P 8 (처음 값을 묻는 것 1 이상), O 6, M 4,
  V 10 (결정 바뀜 4 이상, 그중 상태 낱말 없는 말투 2 이상 / 할 일 진행 4 이상), W 10 ("왜/이유" 없는 말투 5 이상), N 4

실행: python wherewe/data/tools/make_retrieval_questions_v4.py            (초안, status draft)
      python wherewe/data/tools/make_retrieval_questions_v4.py --confirm  (저장소 주인이 검토한 뒤)
"""
import json, pathlib, re, sys
from collections import Counter
from datetime import date

SYN = pathlib.Path(__file__).resolve().parents[1] / "synthetic"
MEETINGS = ["D1", "D2", "D3", "D4"]
STATUS_WORDS = r"됐어|되었|정해졌|잡혔|끝났|결국|바꿨|바뀌|바뀐|아직|지금"

# (번호, 분류, 질문, 정답들, 최신, 메모)  최신은 V 만. 메모: V 는 "결정" / "진행", P 는 "처음" 이면 처음 값을 묻는 것
Q = [
    # ── P 말바꿈 ──
    ("V4P01", "P", "신입 첫날 안내는 직접 만나서 해?", ["DD03"], None, ""),
    ("V4P02", "P", "신입 교육 자료는 어디서 보면 돼?", ["DD04"], None, ""),
    ("V4P03", "P", "사수 역할 하는 선배 일하는 시간은 근무로 쳐 줘?", ["DD06"], None, ""),
    ("V4P04", "P", "웰컴 굿즈 나눠 줘?", ["DD12"], None, ""),
    ("V4P05", "P", "처음에 정한 적응 기간은 몇 주였어?", ["DD01"], None, "처음"),
    ("V4P06", "P", "신입이 실제 업무 코드는 언제부터 보게 돼?", ["DD10"], None, ""),
    ("V4P07", "P", "첫날 오후에는 신입이 뭐 해?", ["DD09"], None, ""),
    ("V4P08", "P", "도우미 선배는 원래 어느 팀 사람으로 붙이려고 했었어?", ["DD02"], None, "처음"),
    # ── O 담당·기한 ──
    ("V4O01", "O", "설문 결과 정리는 누가 언제까지 하기로 했어?", ["TD01"], None, ""),
    ("V4O02", "O", "버디 매칭표 만드는 사람 누구야?", ["TD05"], None, ""),
    ("V4O03", "O", "실습 과제 후보 뽑는 건 언제까지였어?", ["TD08"], None, ""),
    ("V4O04", "O", "5주 일정표 위키에 올리는 마감이 언제야?", ["TD11"], None, ""),
    ("V4O05", "O", "코드 리뷰 참여 안내는 누가 써?", ["TD13"], None, ""),
    ("V4O06", "O", "누가 할지 못 정하고 넘어간 일 있어?", ["TD04", "TD13"], None, ""),
    # ── M 묶기 ──
    ("V4M01", "M", "도윤이 맡은 일 전부 알려줘", ["TD02", "TD05", "TD08", "TD12"], None, ""),
    ("V4M02", "M", "세 번째 회의에서 정한 할 일 목록 보여줘", ["TD08", "TD09", "TD10"], None, ""),
    ("V4M03", "M", "예린이 해야 했던 일 다 알려줘", ["TD01", "TD06", "TD09", "TD11"], None, ""),
    ("V4M04", "M", "수빈이 맡은 일 뭐뭐 있었지?", ["TD07", "TD10"], None, ""),
    # ── V 바뀐 것·최신 (V01~V05 결정, V06~V10 할 일 진행) ──
    ("V4V01", "V", "온보딩 몇 주 해?", ["DD01", "DD07", "DD11"], "DD11", "결정"),
    ("V4V02", "V", "버디는 어느 팀 선배가 맡아?", ["DD02", "DD05"], "DD05", "결정"),
    ("V4V03", "V", "2주 차에 신입은 뭘 해?", ["DD08", "DD10"], "DD10", "결정"),
    ("V4V04", "V", "첫날 오리엔테이션 온라인으로 바뀌었어?", ["DD03", "D2-u019"], "D2-u019", "결정"),   # 다시 꺼냈지만 그대로 감
    ("V4V05", "V", "웰컴 키트는 어떻게 하기로 했어?", ["D2-u021", "DD12"], "DD12", "결정"),           # 미결 → 나중에 정함
    ("V4V06", "V", "위키 온보딩 페이지는 다 만들었어?", ["TD03", "D2-u005", "D3-u002"], "D3-u002", "진행"),
    ("V4V07", "V", "계정 발급 절차는 알아봤어?", ["TD04", "D2-u007", "D3-u003"], "D3-u003", "진행"),
    ("V4V08", "V", "버디 매칭은 끝났어?", ["TD05", "D3-u004", "D4-u002"], "D4-u002", "진행"),
    ("V4V09", "V", "수습 평가 날짜 인사팀이랑 맞췄어?", ["TD10", "D4-u008"], "D4-u008", "진행"),       # 취소됨
    ("V4V10", "V", "버디 가이드 문서 나왔어?", ["TD06"], "TD06", "진행"),                              # 보고가 없는 할 일
    # ── W 이유·논의 ──
    ("V4W01", "W", "온보딩을 처음에 4주로 잡은 이유는?", ["D1-u004", "D1-u005"], None, ""),
    ("V4W02", "W", "버디를 다른 팀 사람으로 바꾼 배경이 뭐야?", ["D2-u003", "D2-u009"], None, ""),
    ("V4W03", "W", "버디 시간을 업무로 인정해 주자고 한 건 무엇 때문이었어?", ["D2-u013", "D2-u014"], None, ""),
    ("V4W04", "W", "자료를 위키로 모으자고 한 사정이 뭐였어?", ["D1-u015"], None, ""),
    ("V4W05", "W", "6주로 늘린 근거가 뭐였어?", ["D3-u010", "D3-u011"], None, ""),
    ("V4W06", "W", "실습 과제를 뺀 건 왜야?", ["D4-u004", "D4-u005"], None, ""),
    ("V4W07", "W", "기간을 5주로 줄인 이유는?", ["D4-u009", "D4-u010"], None, ""),
    ("V4W08", "W", "첫날 오리엔테이션을 대면으로 한 이유는?", ["D2-u018"], None, ""),     # 정할 때(D1)는 이유가 없고 다시 꺼낸 D2 에 있다
    ("V4W09", "W", "신입 발표회 하기로 했어?", ["D1-u018", "D1-u019", "D1-u020", "D3-u017", "D3-u018", "D3-u019",
                                             "D4-u016", "D4-u017"], None, ""),
    ("V4W10", "W", "첫날 오후를 버디랑 보내게 한 건 어떤 의견 때문이었어?", ["D3-u014"], None, ""),
    # ── N 없음 ──
    ("V4N01", "N", "신입 환영 회식은 언제 해?", [], None, ""),
    ("V4N02", "N", "온보딩 끝나고 만족도 설문 다시 받기로 했어?", [], None, ""),
    ("V4N03", "N", "재택하는 신입한테 장비는 택배로 보내?", [], None, ""),
    ("V4N04", "N", "외부 강사 초청 교육 넣기로 했어?", [], None, ""),
]
QUOTA = {"P": 8, "O": 6, "M": 4, "V": 10, "W": 10, "N": 4}


def main(confirm=False):
    items, utts = set(), set()
    for m in MEETINGS:
        lab = json.load(open(SYN / f"{m}.labels.json", encoding="utf-8"))
        items |= {it["id"] for it in lab["decisions"] + lab["action_items"]}
        utts |= {json.loads(line)["id"] for line in open(SYN / f"{m}.script.jsonl", encoding="utf-8")}
    out, seen = [], set()
    for qid, cat, text, gold, latest, memo in Q:
        assert qid not in seen, qid
        seen.add(qid)
        for g in gold:
            assert (g in utts) if re.fullmatch(r"D\d-u\d{3}", g) else (g in items), (qid, g)
        assert (cat == "N") == (not gold), qid
        assert (cat == "V") == (latest is not None) and (latest is None or latest in gold), qid
        out.append({"id": qid, "split": "final", "category": cat, "series": "D", "question": text,
                    "gold": gold, "latest": latest})
    c = Counter(q["category"] for q in out)
    assert dict(c) == QUOTA, c
    no_why = sum(1 for _, cat, t, *_ in Q if cat == "W" and not re.search(r"왜|이유", t))
    v_dec = [t for _, cat, t, _, _, m in Q if cat == "V" and m == "결정"]
    v_prog = sum(1 for _, cat, _, _, _, m in Q if cat == "V" and m == "진행")
    v_dec_plain = sum(1 for t in v_dec if not re.search(STATUS_WORDS, t))
    p_first = sum(1 for _, cat, _, _, _, m in Q if cat == "P" and m == "처음")
    assert no_why >= 5 and len(v_dec) >= 4 and v_dec_plain >= 2 and v_prog >= 4 and p_first >= 1, \
        (no_why, len(v_dec), v_dec_plain, v_prog, p_first)
    doc = {
        "version": "retrieval-v4",
        "status": "confirmed" if confirm else "draft",
        "confirmed_by": "lth2295 (LLM 초안 검토·승인)" if confirm else None,
        "confirmed_at": date.today().isoformat() if confirm else None,
        "note": "전부 가상 데이터. 기준은 wherewe/docs/RETRIEVAL_EVAL_V4.md. 시리즈 D 가 끝난 뒤 묻고, 범위는 시리즈 D 회의 전체",
        "categories": {"P": "말바꿈", "O": "담당·기한", "M": "묶기", "V": "바뀐 것·최신", "W": "이유·논의", "N": "없음"},
        "questions": out,
    }
    path = SYN / "questions_retrieval_v4.json"
    with open(path, "w", encoding="utf-8") as f:
        f.write("{\n")
        for k in ("version", "status", "confirmed_by", "confirmed_at", "note", "categories"):
            f.write(f"  {json.dumps(k)}: {json.dumps(doc[k], ensure_ascii=False)},\n")
        f.write('  "questions": [\n')
        f.write(",\n".join("    " + json.dumps(q, ensure_ascii=False) for q in out))
        f.write("\n  ]\n}\n")
    print(len(out), "문항", dict(sorted(c.items())), f"W 왜/이유 없음 {no_why}, V 결정 {len(v_dec)}(상태 낱말 없음 {v_dec_plain})·진행 {v_prog},"
          f" P 처음 값 {p_first}", doc["status"], "→", path)


if __name__ == "__main__":
    main(confirm="--confirm" in sys.argv)
