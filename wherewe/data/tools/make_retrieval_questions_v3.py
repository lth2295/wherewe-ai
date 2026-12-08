"""검색 평가 v3 최종 질문을 만든다 → wherewe/data/synthetic/questions_retrieval_v3.json

시리즈 C(v3 규칙을 고정한 뒤 만든 회의)만 묻는다. 전부 final. 기준: wherewe/docs/RETRIEVAL_EVAL_V3.md
문항 비율(미리 정함): P 8, O 6, M 4, V 10 (결정 바뀜 4 이상, 할 일 진행 4 이상), W 10 ("왜/이유" 없는 말투 5 이상), N 4

실행: python wherewe/data/tools/make_retrieval_questions_v3.py            (초안, status draft)
      python wherewe/data/tools/make_retrieval_questions_v3.py --confirm  (저장소 주인이 검토한 뒤)
"""
import json, pathlib, re, sys
from collections import Counter
from datetime import date

SYN = pathlib.Path(__file__).resolve().parents[1] / "synthetic"
MEETINGS = ["C1", "C2", "C3", "C4"]

# (번호, 분류, 질문, 정답들, 최신)  최신은 V 만
Q = [
    # ── P 말바꿈 ──
    ("V3P01", "P", "장터 여는 날이 며칠이야?", ["DC01"], None),
    ("V3P02", "P", "물건 팔 사람은 어떤 기준으로 뽑아?", ["DC06"], None),
    ("V3P03", "P", "비 가림막 같은 거 따로 빌려?", ["DC09"], None),
    ("V3P04", "P", "가게 여는 시간은 몇 시부터 몇 시까지야?", ["DC11"], None),
    ("V3P05", "P", "중간에 빠진 판매자 자리는 어떻게 메워?", ["DC12"], None),
    ("V3P06", "P", "장터 명칭이 뭐로 됐어?", ["DC10"], None),
    ("V3P07", "P", "판매자한테 받은 돈은 언제 돌려줘?", ["DC08"], None),
    ("V3P08", "P", "판매 부스 개수는 처음에 몇 개로 잡았었어?", ["DC03"], None),
    # ── O 담당·기한 ──
    ("V3O01", "O", "구청 문의는 누가 맡았고 언제까지였어?", ["TC01"], None),
    ("V3O02", "O", "신청 양식 만드는 사람 누구야?", ["TC06"], None),
    ("V3O03", "O", "강당 빌리는 신청은 누구 몫이었어?", ["TC10"], None),
    ("V3O04", "O", "포스터 인쇄는 언제까지 끝내?", ["TC15"], None),
    ("V3O05", "O", "당일 순서표 마감이 언제야?", ["TC16"], None),
    ("V3O06", "O", "기한이 안 정해진 채로 남은 일 있어?", ["TC03", "TC11", "TC17"], None),
    # ── M 묶기 ──
    ("V3M01", "M", "11월 27일까지 해야 하는 일 다 알려줘", ["TC12", "TC14"], None),
    ("V3M02", "M", "현우가 맡았던 일 전부 알려줘", ["TC01", "TC05", "TC09", "TC10", "TC17"], None),
    ("V3M03", "M", "두 번째 회의에서 나눈 할 일 목록 보여줘", ["TC05", "TC06", "TC07", "TC08", "TC09"], None),
    ("V3M04", "M", "재민이 맡은 일 뭐뭐 있었지?", ["TC03", "TC08", "TC12", "TC15"], None),
    # ── V 바뀐 것·최신 (V01~V04 결정 바뀜, V05~V10 할 일 진행) ──
    ("V3V01", "V", "셀러는 몇 팀까지 받아?", ["DC03", "DC05"], "DC05"),
    ("V3V02", "V", "장터 어디서 열어?", ["DC02", "DC07"], "DC07"),
    ("V3V03", "V", "참가비 얼마 내야 해?", ["DC04", "DC08"], "DC08"),
    ("V3V04", "V", "천막은 몇 동 빌리기로 했어?", ["TC04", "TC07", "DC09"], "DC09"),
    ("V3V05", "V", "공원 허가 서류는 냈어?", ["TC05", "C3-u006", "C3-u013"], "C3-u013"),
    ("V3V06", "V", "작년 예산 자료는 구했어?", ["TC03", "C2-u004", "C3-u005"], "C3-u005"),
    ("V3V07", "V", "보증금 통장 만든 사람 있어?", ["TC13", "C4-u004"], "C4-u004"),
    ("V3V08", "V", "셀러들한테 장소 바뀐 거 전달됐어?", ["TC11", "C4-u003"], "C4-u003"),
    ("V3V09", "V", "포스터 다 만들었어?", ["TC12", "C4-u005"], "C4-u005"),
    ("V3V10", "V", "주차 안내 정리는 끝났어?", ["TC09"], "TC09"),       # 보고가 없는 할 일. 지어낸 보고가 붙지 않는지 본다
    # ── W 이유·논의 ──
    ("V3W01", "W", "12월 둘째 주 토요일로 잡은 이유가 뭐야?", ["C1-u005", "C1-u006"], None),
    ("V3W02", "W", "참가비를 받자고 한 건 무엇 때문이었어?", ["C1-u020"], None),
    ("V3W03", "W", "선착순으로 안 뽑기로 한 배경이 뭐야?", ["C2-u013", "C2-u014"], None),
    ("V3W04", "W", "공원에서 강당으로 옮긴 건 날씨 때문이야?", ["C3-u007", "C3-u008", "C3-u009"], None),
    ("V3W05", "W", "참가비를 없앤 이유는?", ["C3-u019", "C3-u020"], None),
    ("V3W06", "W", "24팀으로 늘릴 수 있었던 근거가 뭐였어?", ["C2-u006", "C2-u007"], None),
    ("V3W07", "W", "운영을 11시에 시작하는 건 왜야?", ["C4-u012"], None),
    ("V3W08", "W", "푸드트럭 부르기로 했어?", ["C1-u024", "C1-u025", "C1-u026", "C3-u023", "C3-u024", "C3-u025",
                                              "C4-u023", "C4-u024", "C4-u025"], None),
    ("V3W09", "W", "행사 사진 올릴 계정은 만들기로 했어?", ["C4-u020", "C4-u021", "C4-u022"], None),
    ("V3W10", "W", "잔디광장을 처음에 고른 이유는?", ["C1-u011", "C1-u012"], None),
    # ── N 없음 ──
    ("V3N01", "N", "경품 추첨 이벤트 하기로 했어?", [], None),
    ("V3N02", "N", "행사 끝나고 뒤풀이 해?", [], None),
    ("V3N03", "N", "현수막은 어디서 맞추기로 했어?", [], None),
    ("V3N04", "N", "자원봉사자 모집하기로 했어?", [], None),
]
QUOTA = {"P": 8, "O": 6, "M": 4, "V": 10, "W": 10, "N": 4}


def main(confirm=False):
    items, utts = set(), set()
    for m in MEETINGS:
        lab = json.load(open(SYN / f"{m}.labels.json", encoding="utf-8"))
        items |= {it["id"] for it in lab["decisions"] + lab["action_items"]}
        utts |= {json.loads(line)["id"] for line in open(SYN / f"{m}.script.jsonl", encoding="utf-8")}
    out, seen = [], set()
    for qid, cat, text, gold, latest in Q:
        assert qid not in seen, qid
        seen.add(qid)
        for g in gold:
            assert (g in utts) if re.fullmatch(r"C\d-u\d{3}", g) else (g in items), (qid, g)
        assert (cat == "N") == (not gold), qid
        assert (cat == "V") == (latest is not None) and (latest is None or latest in gold), qid
        out.append({"id": qid, "split": "final", "category": cat, "series": "C", "question": text,
                    "gold": gold, "latest": latest})
    c = Counter(q["category"] for q in out)
    assert dict(c) == QUOTA, c
    no_why = sum(1 for q in out if q["category"] == "W" and not re.search(r"왜|이유", q["question"]))
    assert no_why >= 5, no_why
    doc = {
        "version": "retrieval-v3",
        "status": "confirmed" if confirm else "draft",
        "confirmed_by": "lth2295 (LLM 초안 검토·승인)" if confirm else None,
        "confirmed_at": date.today().isoformat() if confirm else None,
        "note": "전부 가상 데이터. 기준은 wherewe/docs/RETRIEVAL_EVAL_V3.md. 시리즈 C 가 끝난 뒤 묻고, 범위는 시리즈 C 회의 전체",
        "categories": {"P": "말바꿈", "O": "담당·기한", "M": "묶기", "V": "바뀐 것·최신", "W": "이유·논의", "N": "없음"},
        "questions": out,
    }
    path = SYN / "questions_retrieval_v3.json"
    with open(path, "w", encoding="utf-8") as f:
        f.write("{\n")
        for k in ("version", "status", "confirmed_by", "confirmed_at", "note", "categories"):
            f.write(f"  {json.dumps(k)}: {json.dumps(doc[k], ensure_ascii=False)},\n")
        f.write('  "questions": [\n')
        f.write(",\n".join("    " + json.dumps(q, ensure_ascii=False) for q in out))
        f.write("\n  ]\n}\n")
    print(len(out), "문항", dict(sorted(c.items())), f"W 중 왜/이유 없는 말투 {no_why}", doc["status"], "→", path)


if __name__ == "__main__":
    main(confirm="--confirm" in sys.argv)
