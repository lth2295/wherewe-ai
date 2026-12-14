"""검색·답변 평가 시리즈 F 최종 질문을 만든다 → wherewe/data/synthetic/questions_retrieval_v6.json

시리즈 F(docs/SERIES_F_EVAL.md 를 고정한 뒤 만든 회의)만 묻는다. 전부 final. 기준: wherewe/docs/SERIES_F_EVAL.md 5절
문항 비율(미리 정함): P 8 (회의록과 다른 이름으로 묻기 3 이상, 그중 회의에서 한 이름만 쓴 항목 1 이상, 처음 값 1 이상), O 6, M 4,
  V 10 (결정 바뀜 4 이상, 그중 상태 낱말 없는 말투 2 이상 / 할 일 진행 4 이상),
  W 10 ("왜/이유" 없는 말투 5 이상, 같은 회의에 비슷한 결정이 있는 결정의 이유 2 이상), N 4 (다른 이름 함정 1 이상)
LLM 초안 → 저장소 주인 검토·확정.

실행: python wherewe/data/tools/make_retrieval_questions_v6.py            (초안, status draft)
      python wherewe/data/tools/make_retrieval_questions_v6.py --confirm  (저장소 주인이 검토한 뒤)
"""
import json, pathlib, re, sys
from collections import Counter
from datetime import date

SYN = pathlib.Path(__file__).resolve().parents[1] / "synthetic"
MEETINGS = ["F1", "F2", "F3", "F4"]
STATUS_WORDS = r"됐어|되었|정해졌|잡혔|끝났|결국|바꿨|바뀌|바뀐|아직|지금"

# (번호, 분류, 질문, 정답들, 최신, 메모)  최신은 V 만. 메모: V "결정"/"진행", P "처음"(처음 값) "다른"(다른 이름, 회의 안에 두 이름)
#   "한이름"(다른 이름, 회의에서는 한 이름만), W "비슷"(같은 회의에 비슷한 결정), N "함정"(다른 이름 함정)
Q = [
    # ── P 말바꿈 ──
    ("V6P01", "P", "책 읽어 주는 시간은 무슨 요일에 해?", ["DF03"], None, "다른"),
    ("V6P02", "P", "다른 도서관 책 빌려오는 거 방학엔 몇 권까지 돼?", ["DF08"], None, "한이름"),
    ("V6P03", "P", "겨울 독서 마라톤은 몇 주 동안 해?", ["DF05"], None, "다른"),
    ("V6P04", "P", "추천 책 진열대는 어디에 만들어?", ["DF12"], None, "다른"),
    ("V6P05", "P", "프로그램은 처음에 언제 시작하려고 했었어?", ["DF01"], None, "처음"),
    ("V6P06", "P", "방학 프로그램 하려면 돈 내야 해?", ["DF04", "DF11"], None, ""),
    ("V6P07", "P", "끝까지 했다고 치려면 몇 권 읽어야 돼?", ["DF09"], None, ""),
    ("V6P08", "P", "아기 책 선물 꾸러미 몇 개 남았대?", ["TF03", "F2-u003"], None, "한이름"),
    # ── O 담당·기한 ──
    ("V6O01", "O", "스토리텔링 클래스 강사 섭외는 누가 언제까지 하기로 했어?", ["TF01"], None, ""),
    ("V6O02", "O", "챌린지 기록장은 누가 만들어?", ["TF02"], None, ""),
    ("V6O03", "O", "북큐레이션 코너 책은 누가 언제까지 골라?", ["TF08"], None, ""),        # 회의 주제(북큐레이션)와 겹침
    ("V6O04", "O", "책갈피 세트 주문은 언제까지야?", ["TF11"], None, ""),
    ("V6O05", "O", "신청 페이지 여는 건 누가 해?", ["TF12"], None, ""),
    ("V6O06", "O", "담당 안 정하고 넘어간 일 있어?", ["TF04", "TF07", "TF12"], None, ""),
    # ── M 묶기 ──
    ("V6M01", "M", "태오가 맡은 일 전부 알려줘", ["TF01", "TF06", "TF09", "TF11", "TF13"], None, ""),
    ("V6M02", "M", "세 번째 회의에서 정한 할 일 목록 보여줘", ["TF08", "TF09", "TF10"], None, ""),
    ("V6M03", "M", "챌린지 완주 관련해서 정한 거 다 알려줘", ["DF07", "DF09", "DF14"], None, ""),
    ("V6M04", "M", "나연이 맡은 일 전부 알려줘", ["TF02", "F2-u006", "TF08", "TF10"], None, ""),
    # ── V 바뀐 것·최신 ──
    ("V6V01", "V", "프로그램 언제 시작해?", ["DF01", "DF10"], "DF10", "결정"),
    ("V6V02", "V", "참가 대상 몇 학년까지야?", ["DF02", "DF06"], "DF06", "결정"),
    ("V6V03", "V", "챌린지 다 하면 뭐 줘?", ["DF07", "DF14"], "DF14", "결정"),
    ("V6V04", "V", "참가비 결국 받기로 했어?", ["DF04", "DF11"], "DF11", "결정"),
    ("V6V05", "V", "챌린지 기록장 다 만들었어?", ["TF02", "F2-u004", "F3-u002"], "F3-u002", "진행"),
    ("V6V06", "V", "에코백 주문 넣었어?", ["TF05", "TF10", "F4-u004", "F4-u006"], "F4-u006", "진행"),
    ("V6V07", "V", "홍보 포스터는 붙였어?", ["TF04", "F2-u006", "F3-u003"], "F3-u003", "진행"),
    ("V6V08", "V", "북큐레이션 책 다 골랐어?", ["TF08", "F4-u002"], "F4-u002", "진행"),
    ("V6V09", "V", "시작일 바뀐 공지 올라갔어?", ["TF09", "F4-u003"], "F4-u003", "진행"),
    ("V6V10", "V", "상호대차 안내문은 고쳤어?", ["TF06"], "TF06", "진행"),          # 보고 없이 사라진 할 일
    # ── W 이유·논의 ──
    ("V6W01", "W", "프로그램을 일찍 시작하려고 한 이유는?", ["F1-u002", "F1-u003"], None, ""),
    ("V6W02", "W", "참가 대상을 처음에 1~3학년으로 한 근거가 뭐야?", ["F1-u006"], None, ""),
    ("V6W03", "W", "4학년까지 넓힌 사정이 뭐였어?", ["F2-u007", "F2-u008", "F2-u010"], None, ""),
    ("V6W04", "W", "참가비 안 받는 건 왜야?", ["F3-u012"], None, ""),                 # 정할 때(F1)는 이유가 없고 다시 꺼낸 F3 에 있다
    ("V6W05", "W", "시작일을 미룬 까닭은?", ["F3-u007", "F3-u008"], None, ""),
    ("V6W06", "W", "완주 선물을 주기로 한 계기가 뭐였어?", ["F2-u013"], None, "비슷"),
    ("V6W07", "W", "완주 기준을 열 권으로 한 건 왜?", ["F2-u017"], None, "비슷"),
    ("V6W08", "W", "에코백을 뺀 이유가 뭐야?", ["F4-u004", "F4-u005"], None, ""),
    ("V6W09", "W", "상호대차 권수를 늘린 배경은?", ["F2-u020"], None, ""),
    ("V6W10", "W", "북큐레이션 첫 주제를 겨울 동물로 고른 건 어떤 생각에서야?", ["F3-u019"], None, "비슷"),
    # ── N 없음 ──
    ("V6N01", "N", "어르신 책 꾸러미 배달은 언제부터 해?", [], None, "함정"),             # '꾸러미'가 북스타트 꾸러미와 겹침
    ("V6N02", "N", "걷기 마라톤 행사 신청은 어디서 받아?", [], None, "함정"),           # 이름만 나오고 정보는 없음. '마라톤'이 챌린지의 다른 이름과 겹침
    ("V6N03", "N", "방학 동안 열람실 운영 시간 바꿔?", [], None, ""),
    ("V6N04", "N", "자원봉사자 더 뽑기로 했어?", [], None, ""),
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
            assert (g in utts) if re.fullmatch(r"F\d-u\d{3}", g) else (g in items), (qid, g)
        assert (cat == "N") == (not gold), qid
        assert (cat == "V") == (latest is not None) and (latest is None or latest in gold), qid
        out.append({"id": qid, "split": "final", "category": cat, "series": "F", "question": text,
                    "gold": gold, "latest": latest})
    c = Counter(q["category"] for q in out)
    assert dict(c) == QUOTA, c
    no_why = sum(1 for _, cat, t, *_ in Q if cat == "W" and not re.search(r"왜|이유", t))
    v_dec = [t for _, cat, t, _, _, m in Q if cat == "V" and m == "결정"]
    v_prog = sum(1 for _, cat, _, _, _, m in Q if cat == "V" and m == "진행")
    v_dec_plain = sum(1 for t in v_dec if not re.search(STATUS_WORDS, t))
    p_first = sum(1 for _, cat, _, _, _, m in Q if cat == "P" and m == "처음")
    w_sib = sum(1 for _, cat, _, _, _, m in Q if cat == "W" and m == "비슷")
    p_alias = sum(1 for _, cat, _, _, _, m in Q if cat == "P" and m in ("다른", "한이름"))
    p_one = sum(1 for _, cat, _, _, _, m in Q if cat == "P" and m == "한이름")
    n_trap = sum(1 for _, cat, _, _, _, m in Q if cat == "N" and m == "함정")
    assert no_why >= 5 and w_sib >= 2 and len(v_dec) >= 4 and v_dec_plain >= 2 and v_prog >= 4 and p_first >= 1, \
        (no_why, w_sib, len(v_dec), v_dec_plain, v_prog, p_first)
    assert p_alias >= 3 and p_one >= 1 and n_trap >= 1, (p_alias, p_one, n_trap)
    doc = {
        "version": "retrieval-v6",
        "status": "confirmed" if confirm else "draft",
        "confirmed_by": "LLM 초안 → LLM 재검토 (lth2295 가 확정을 위임, 12-14)" if confirm else None,
        "confirmed_at": date.today().isoformat() if confirm else None,
        "note": "전부 가상 데이터. 기준은 wherewe/docs/SERIES_F_EVAL.md. 시리즈 F 가 끝난 뒤 묻고, 범위는 시리즈 F 회의 전체",
        "categories": {"P": "말바꿈", "O": "담당·기한", "M": "묶기", "V": "바뀐 것·최신", "W": "이유·논의", "N": "없음"},
        "questions": out,
    }
    path = SYN / "questions_retrieval_v6.json"
    with open(path, "w", encoding="utf-8") as f:
        f.write("{\n")
        for k in ("version", "status", "confirmed_by", "confirmed_at", "note", "categories"):
            f.write(f"  {json.dumps(k)}: {json.dumps(doc[k], ensure_ascii=False)},\n")
        f.write('  "questions": [\n')
        f.write(",\n".join("    " + json.dumps(q, ensure_ascii=False) for q in out))
        f.write("\n  ]\n}\n")
    print(len(out), "문항", dict(sorted(c.items())), f"W 왜/이유 없음 {no_why}·비슷한 결정 {w_sib}, V 결정 {len(v_dec)}(상태 낱말 없음 {v_dec_plain})·진행 {v_prog},"
          f" P 처음 값 {p_first}·다른 이름 {p_alias}(한 이름만 {p_one}), N 함정 {n_trap}", doc["status"], "→", path)


if __name__ == "__main__":
    main(confirm="--confirm" in sys.argv)
