"""검색 평가 v5 최종 질문을 만든다 → wherewe/data/synthetic/questions_retrieval_v5.json

시리즈 E(v5 규칙을 고정한 뒤 만든 회의)만 묻는다. 전부 final. 기준: wherewe/docs/RETRIEVAL_EVAL_V5.md
문항 비율(미리 정함): P 8 (처음 값을 묻는 것 1 이상), O 6, M 4,
  V 10 (결정 바뀜 4 이상, 그중 상태 낱말 없는 말투 2 이상 / 할 일 진행 4 이상),
  W 10 ("왜/이유" 없는 말투 5 이상, 같은 회의에 비슷한 결정이 있는 결정의 이유 2 이상), N 4

실행: python wherewe/data/tools/make_retrieval_questions_v5.py            (초안, status draft)
      python wherewe/data/tools/make_retrieval_questions_v5.py --confirm  (저장소 주인이 검토한 뒤)
"""
import json, pathlib, re, sys
from collections import Counter
from datetime import date

SYN = pathlib.Path(__file__).resolve().parents[1] / "synthetic"
MEETINGS = ["E1", "E2", "E3", "E4"]
STATUS_WORDS = r"됐어|되었|정해졌|잡혔|끝났|결국|바꿨|바뀌|바뀐|아직|지금"

# (번호, 분류, 질문, 정답들, 최신, 메모)  최신은 V 만. 메모: V 는 "결정" / "진행", P 는 "처음" 이면 처음 값을 묻는 것,
#   W 는 "비슷" 이면 같은 회의에 비슷한 주제의 결정이 있는 결정의 이유를 묻는 것
Q = [
    # ── P 말바꿈 ──
    ("V5P01", "P", "겨울 음료는 처음에 한 잔에 얼마로 정했었어?", ["DE03"], None, "처음"),
    ("V5P02", "P", "따뜻한 와인 음료에 술 들어가?", ["DE05"], None, ""),
    ("V5P03", "P", "와플 비슷한 디저트 새로 들여?", ["DE10"], None, ""),
    ("V5P04", "P", "쿠폰 몇 번 찍으면 한 잔 공짜야?", ["DE07"], None, ""),
    ("V5P05", "P", "겨울 메뉴는 처음에 언제부터 팔려고 했었어?", ["DE01"], None, "처음"),
    ("V5P06", "P", "크로플 아침에도 주문할 수 있어?", ["DE12"], None, ""),
    ("V5P07", "P", "시즌 한정 음료 사도 쿠폰 찍어 줘?", ["DE08"], None, ""),
    ("V5P08", "P", "연말 케이크 미리 주문 받아?", ["DE14"], None, ""),
    # ── O 담당·기한 ──
    ("V5O01", "O", "단골 적립 카드는 누가 언제까지 만들기로 했어?", ["TE05"], None, ""),        # 회의 주제(단골 적립)와 겹침
    ("V5O02", "O", "뱅쇼 레시피 시험은 누가 맡았어?", ["TE01"], None, ""),
    ("V5O03", "O", "영업시간 안내문은 언제까지 붙이기로 했어?", ["TE03"], None, ""),
    ("V5O04", "O", "크로플 기계 빌리는 거 누가 알아봐?", ["TE08"], None, ""),
    ("V5O05", "O", "가격표 POP 바꾸는 건 누가 해?", ["TE13"], None, ""),
    ("V5O06", "O", "기한 안 정하고 맡긴 일 있어?", ["TE02", "TE06"], None, ""),
    # ── M 묶기 ──
    ("V5M01", "M", "가람이 맡은 일 전부 알려줘", ["TE01", "TE07", "TE08", "TE12"], None, ""),
    ("V5M02", "M", "두 번째 회의에서 정한 할 일 목록 보여줘", ["TE05", "TE06", "TE07"], None, ""),
    ("V5M03", "M", "소연이 해야 했던 일 다 알려줘", ["TE03", "TE06", "TE09", "TE11"], None, ""),
    ("V5M04", "M", "담당 없이 넘어간 일 뭐뭐 있었지?", ["TE04", "TE10", "TE13"], None, ""),
    # ── V 바뀐 것·최신 (V01~V05 결정, V06~V10 할 일 진행) ──
    ("V5V01", "V", "겨울 메뉴 언제부터 팔아?", ["DE01", "DE09"], "DE09", "결정"),
    ("V5V02", "V", "겨울 음료 한 잔에 얼마야?", ["DE03", "DE06", "DE13"], "DE13", "결정"),
    ("V5V03", "V", "유자차도 겨울 메뉴로 나와?", ["DE02", "DE11"], "DE11", "결정"),
    ("V5V04", "V", "평일 마감 다시 10시로 바뀌었어?", ["DE04", "E3-u010"], "E3-u010", "결정"),      # 다시 꺼냈지만 그대로 감
    ("V5V05", "V", "크리스마스 케이크 예약은 결국 어떻게 했어?", ["E2-u024", "DE14"], "DE14", "결정"),  # 미결 → 나중에 정함
    ("V5V06", "V", "유자청 거래처는 알아봤어?", ["TE02", "E2-u003", "E3-u003"], "E3-u003", "진행"),   # 담당이 바뀜
    ("V5V07", "V", "컵홀더 주문은 했어?", ["TE04", "E2-u005", "E3-u006"], "E3-u006", "진행"),         # 취소됨
    ("V5V08", "V", "스탬프 카드 나왔어?", ["TE05", "E3-u004"], "E3-u004", "진행"),
    ("V5V09", "V", "메뉴판에 겨울 음료 넣는 건 어떻게 됐어?", ["TE06", "TE11"], "TE11", "진행"),      # 보고 없이 새 할 일로 이어짐
    ("V5V10", "V", "크로플 사진은 찍었어?", ["TE10", "E4-u004"], "E4-u004", "진행"),
    # ── W 이유·논의 ──
    ("V5W01", "W", "겨울 메뉴를 처음에 12월부터 하자고 한 이유는?", ["E1-u004", "E1-u005"], None, ""),
    ("V5W02", "W", "뱅쇼랑 유자차를 고른 이유가 뭐야?", ["E1-u009", "E1-u010"], None, "비슷"),      # 같은 회의에 가격 결정
    ("V5W03", "W", "뱅쇼에서 술을 뺀 건 무엇 때문이야?", ["E2-u007", "E2-u008"], None, ""),
    ("V5W04", "W", "음료값을 5백 원 올린 배경이 뭐야?", ["E2-u012", "E2-u013"], None, ""),
    ("V5W05", "W", "적립을 도장 카드로 한 건 어떤 얘기 때문이었어?", ["E2-u016", "E2-u017"], None, "비슷"),  # 같은 회의에 적립 결정 둘
    ("V5W06", "W", "평일에 9시에 닫는 건 왜야?", ["E3-u008", "E3-u009"], None, ""),      # 정할 때(E1)는 이유가 없고 다시 꺼낸 E3 에 있다
    ("V5W07", "W", "시즌 시작을 앞당긴 사정이 뭐였어?", ["E3-u011", "E3-u012"], None, ""),
    ("V5W08", "W", "유자차를 뺀 근거가 뭐야?", ["E3-u003", "E3-u015", "E3-u016"], None, ""),
    ("V5W09", "W", "크로플을 오후에만 파는 건 왜야?", ["E4-u006", "E4-u007"], None, ""),
    ("V5W10", "W", "크리스마스 이벤트 하기로 했어?", ["E1-u019", "E1-u020", "E1-u021", "E4-u018", "E4-u019"], None, ""),
    # ── N 없음 ──
    ("V5N01", "N", "아르바이트 새로 뽑기로 했어?", [], None, ""),
    ("V5N02", "N", "배달 앱에 들어가기로 했어?", [], None, ""),
    ("V5N03", "N", "원두 바꾸기로 했어?", [], None, ""),
    ("V5N04", "N", "연말에 며칠 쉬어?", [], None, ""),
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
            assert (g in utts) if re.fullmatch(r"E\d-u\d{3}", g) else (g in items), (qid, g)
        assert (cat == "N") == (not gold), qid
        assert (cat == "V") == (latest is not None) and (latest is None or latest in gold), qid
        out.append({"id": qid, "split": "final", "category": cat, "series": "E", "question": text,
                    "gold": gold, "latest": latest})
    c = Counter(q["category"] for q in out)
    assert dict(c) == QUOTA, c
    no_why = sum(1 for _, cat, t, *_ in Q if cat == "W" and not re.search(r"왜|이유", t))
    v_dec = [t for _, cat, t, _, _, m in Q if cat == "V" and m == "결정"]
    v_prog = sum(1 for _, cat, _, _, _, m in Q if cat == "V" and m == "진행")
    v_dec_plain = sum(1 for t in v_dec if not re.search(STATUS_WORDS, t))
    p_first = sum(1 for _, cat, _, _, _, m in Q if cat == "P" and m == "처음")
    w_sib = sum(1 for _, cat, _, _, _, m in Q if cat == "W" and m == "비슷")
    assert no_why >= 5 and w_sib >= 2 and len(v_dec) >= 4 and v_dec_plain >= 2 and v_prog >= 4 and p_first >= 1, \
        (no_why, w_sib, len(v_dec), v_dec_plain, v_prog, p_first)
    doc = {
        "version": "retrieval-v5",
        "status": "confirmed" if confirm else "draft",
        "confirmed_by": "lth2295 (LLM 초안 검토·승인)" if confirm else None,
        "confirmed_at": date.today().isoformat() if confirm else None,
        "note": "전부 가상 데이터. 기준은 wherewe/docs/RETRIEVAL_EVAL_V5.md. 시리즈 E 가 끝난 뒤 묻고, 범위는 시리즈 E 회의 전체",
        "categories": {"P": "말바꿈", "O": "담당·기한", "M": "묶기", "V": "바뀐 것·최신", "W": "이유·논의", "N": "없음"},
        "questions": out,
    }
    path = SYN / "questions_retrieval_v5.json"
    with open(path, "w", encoding="utf-8") as f:
        f.write("{\n")
        for k in ("version", "status", "confirmed_by", "confirmed_at", "note", "categories"):
            f.write(f"  {json.dumps(k)}: {json.dumps(doc[k], ensure_ascii=False)},\n")
        f.write('  "questions": [\n')
        f.write(",\n".join("    " + json.dumps(q, ensure_ascii=False) for q in out))
        f.write("\n  ]\n}\n")
    print(len(out), "문항", dict(sorted(c.items())), f"W 왜/이유 없음 {no_why}·비슷한 결정 {w_sib}, V 결정 {len(v_dec)}(상태 낱말 없음 {v_dec_plain})·진행 {v_prog},"
          f" P 처음 값 {p_first}", doc["status"], "→", path)


if __name__ == "__main__":
    main(confirm="--confirm" in sys.argv)
