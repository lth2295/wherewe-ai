"""시리즈 F 답변 평가(docs/SERIES_F_EVAL.md 6절)의 정답 요약. 질문은 questions_retrieval_v6.json 그대로, 정답 요약만 붙인다.
기준 문서를 커밋한 뒤에 만들었다. LLM 초안 → 저장소 주인 검토·확정 (확정하면 --confirm).

  python wherewe/data/tools/make_answer_gold_f.py              # 초안 (이미 확정된 파일은 덮어쓰지 않는다)
  python wherewe/data/tools/make_answer_gold_f.py --confirm    # 저장소 주인이 검토한 뒤

정답 요약은 판정(answer-judge-v1)이 "핵심 값이 같은가"를 볼 글이다. 핵심 값만 쓰고, 괄호 안은 덧붙여도 되는 맥락이다.
N(없음) 질문은 정답 요약이 없고 "나오지 않았어요"(not_found)가 정답이다. 형식은 answers_rag_gold.json 과 같다.
"""
import json, pathlib, sys
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parents[3]
SYN = ROOT / "wherewe/data/synthetic"
OUT = SYN / "answers_rag_gold_f.json"
SRC = SYN / "questions_retrieval_v6.json"

GOLD = {
    # ── P ──
    "V6P01": "스토리텔링 클래스(책 읽어 주는 시간)는 매주 화요일 오후 2시에 한다. (마지막 회의에서 목요일로 바꾸자는 말이 나왔지만 정하지 않음)",
    "V6P02": "프로그램 기간에는 상호대차를 한 사람당 5권까지 신청할 수 있다. (평소 3권)",
    "V6P03": "윈터 리딩 챌린지(겨울 독서 마라톤)는 방학 6주 동안 한다.",
    "V6P04": "어린이실 입구에 북큐레이션 코너(추천 책 진열대)를 만든다.",
    "V6P05": "처음에는 1월 6일에 시작하기로 했다. (뒤에 1월 13일로 미룸)",
    "V6P06": "참가비는 받지 않는다. (3천 원을 받자는 말이 나왔지만 그대로 무료)",
    "V6P07": "방학 동안 책 10권.",
    "V6P08": "북스타트 꾸러미는 40개 남았다.",
    # ── O ──
    "V6O01": "태오가 11월 6일(금)까지.",
    "V6O02": "나연 (기한은 정하지 않음).",
    "V6O03": "나연이 11월 20일(금)까지.",
    "V6O04": "11월 26일(목)까지 (태오).",
    "V6O05": "담당을 정하지 않았다 (12월 1일 아침에 열어야 함).",
    "V6O06": "있다: 신청 페이지 열기는 지금도 담당이 없다. (홍보 포스터는 다음 회의에서 나연이 맡았고, 신청 폼은 담당 없이 넘어갔다가 태오가 만들었다)",
    # ── M ──
    "V6M01": "스토리텔링 클래스 강사 섭외, 상호대차 안내문 고치기, 시작일 변경 공지 올리기, 책갈피 세트 주문, 스토리텔링 클래스 요일을 강사님께 다시 묻기. (담당 없이 넘어갔던 신청 폼도 태오가 만들었다)",
    "V6M02": "북큐레이션 코너 책 고르기(나연), 시작일 변경 공지 올리기(태오), 에코백 주문(나연).",
    "V6M03": "완주 선물은 에코백으로 했다가 책갈피 세트로 바꿨고, 완주 기준은 방학 동안 책 10권.",
    "V6M04": "윈터 리딩 챌린지 기록장 만들기, 홍보 포스터 붙이기, 북큐레이션 코너 책 고르기, 에코백 주문.",
    # ── V ──
    "V6V01": "1월 13일에 시작한다. (처음 1월 6일에서 미룸)",
    "V6V02": "초등 4학년까지. (처음 1~3학년에서 넓힘)",
    "V6V03": "책갈피 세트를 준다. (처음 에코백에서 바꿈)",
    "V6V04": "받지 않는다. (다시 얘기했지만 무료 그대로)",
    "V6V05": "다 만들어서 인쇄소에 100부 맡겼다.",
    "V6V06": "넣지 않았다. 단가가 올라 에코백은 빼고 책갈피 세트로 바꿨다.",
    "V6V07": "붙였다 (나연이 목요일에).",
    "V6V08": "아직 절반쯤 골랐다 (나머지는 이번 주에).",
    "V6V09": "올라갔다 (학교 공문이 나와 수요일에 올림).",
    "V6V10": "태오가 고치기로 했지만, 그 뒤 고쳤다는 말은 나오지 않았다.",
    # ── W ──
    "V6W01": "작년에 방학 시작하고 2주 지나서 열었더니 신청이 적었기 때문이다.",
    "V6W02": "작년에 저학년이 제일 많이 왔기 때문이다.",
    "V6W03": "4학년 부모님 문의가 많았고(형제와 같이 오고 싶어 함), 한 반 스무 명이라 다섯 명 정도 더 받을 수 있어서다.",
    "V6W04": "올해는 구청 지원금으로 재료비가 다 나오고, 돈을 받으면 정산이 복잡해지기 때문이다.",
    "V6W05": "근처 초등학교 방학식이 1월 9일로 늦어져서, 1월 6일이면 아이들이 아직 학교에 있기 때문이다.",
    "V6W06": "작년에는 아무것도 주지 않아 아이들이 중간에 많이 그만뒀기 때문이다.",
    "V6W07": "6주에 열 권이면 저학년도 할 만하기 때문이다.",
    "V6W08": "다시 견적을 보니 에코백 단가가 올라 예산을 넘었고, 책갈피 세트는 반값이고 아이들도 좋아해서다.",
    "V6W09": "방학 때 상호대차 신청이 몰리는데 지금 한 사람당 세 권으로는 모자라서다.",
    "V6W10": "겨울이니까 겨울 동물로 하자는 제안이었다.",
}


def main(confirm=False):
    if OUT.exists() and json.loads(OUT.read_text(encoding="utf-8")).get("status") == "confirmed" and not confirm:
        sys.exit(f"이미 확정된 파일: {OUT}")
    qs = json.loads(SRC.read_text(encoding="utf-8"))["questions"]
    out = []
    for q in qs:
        n = q["category"] == "N"
        assert n == (q["id"] not in GOLD), q["id"]
        out.append({"id": q["id"], "series": q["series"], "category": q["category"], "question": q["question"], "gold": q["gold"],
                    "latest": q["latest"], "expect": "not_found" if n else "answer", "gold_answer": None if n else GOLD[q["id"]]})
    doc = {"version": "answer-rag-f1", "status": "confirmed" if confirm else "draft",
           "confirmed_by": "LLM 초안 → LLM 재검토 (lth2295 가 확정을 위임, 12-14)" if confirm else None,
           "confirmed_at": date.today().isoformat() if confirm else None,
           "note": "전부 가상 데이터. 기준은 wherewe/docs/SERIES_F_EVAL.md. 질문·정답 근거는 questions_retrieval_v6.json 그대로, 정답 요약만 붙임",
           "questions": out}
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("{\n")
        for k in ("version", "status", "confirmed_by", "confirmed_at", "note"):
            f.write(f"  {json.dumps(k)}: {json.dumps(doc[k], ensure_ascii=False)},\n")
        f.write('  "questions": [\n' + ",\n".join("    " + json.dumps(q, ensure_ascii=False) for q in out) + "\n  ]\n}\n")
    print(len(out), "문항", doc["status"], "→", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main(confirm="--confirm" in sys.argv)
