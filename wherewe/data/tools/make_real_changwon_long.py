"""긴 실제 회의 한 번 (docs/REAL_MEETING.md 9절): 창원시의회 2024 행정사무감사 기획행정위원회 제2일(기획조정실)에서
위원 네 명의 질의가 이어진 연속 구간(발언 105~255, 151줄)을 E2E 실행기 대본으로 만든다. 1절 회의(206~255)를 포함한다. 모델 호출 없음 (0원).

  python wherewe/data/tools/make_real_changwon_long.py <받은 PDF 경로>
  → wherewe/data/real/changwon_20240613_long.json

- 원문·이용 근거·바꾼 것은 make_real_changwon.py 와 같다 (쪽 머리 지움, 사람 이름은 역할로).
- 안건은 회의록에 없어서, 위원장이 다음 위원에게 질의를 넘기는 발언(146·188·232)으로 나눈 위원별 질의 덩어리를 쓴다.
"""
import hashlib
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from make_real_changwon import PAGE_MARK, URL, turns   # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[3]
OUT = ROOT / "wherewe/data/real/changwon_20240613_long.json"
FIRST, LAST = 105, 255
SPEAKERS = {"위원장 김경수": "위원장", "김묘정 위원": "가 위원", "진형익 위원": "나 위원", "문순규 위원": "라 위원", "김미나 위원": "마 위원",
            "기획조정실장 류효종": "기획조정실장", "정책기획관 김태호": "정책기획관"}
IN_TEXT = {"김묘정 위원님": "가 위원님", "진형익 위원님": "나 위원님", "김헌일 위원님": "다 위원님", "문순규 위원님": "라 위원님",
           "김미나 위원님": "마 위원님", "김묘정 위원입니다": "가 위원입니다", "김미나 위원입니다": "마 위원입니다", "진형익입니다": "나 위원입니다"}
NAMES = re.compile(r"김경수|김묘정|진형익|문순규|김미나|김헌일|류효종|김태호")
AGENDAS = ["라 위원 질의", "마 위원 질의", "가 위원 질의", "나 위원 질의"]
AGENDA_AT = [(105, 0), (146, 1), (188, 2), (232, 3)]      # 위원장이 질의를 넘기는 발언부터 다음 안건
# 실행 전에 정한 질문: (그 발언 뒤에 묻는다, 질문). 앞부분 기억(①은 약 90줄 전), 중간, 바로 앞 순서
ASKS = [(200, "통합 재정 인센티브 기간 연장은 어떻게 하기로 했어?"), (230, "국가산단 인센티브 자료는 누가 챙기기로 했어?"),
        (245, "원본 파일 확인은 누가 하기로 했어?")]


def main(pdf):
    pdf = pathlib.Path(pdf)
    T = turns(pdf)
    lines, nos = [], []
    for i in range(FIRST, LAST + 1):
        u = PAGE_MARK.sub(" ", T[i]).strip()
        m = re.match(r"○(위원장 \S+|\S+ 위원|\S+ \S+) (.*)", u)
        assert m and m.group(1) in SPEAKERS, (i, u[:40])
        said = m.group(2)
        for a, b in IN_TEXT.items():
            said = said.replace(a, b)
        assert not NAMES.search(said), (i, said)
        ag = max((s, a) for s, a in AGENDA_AT if s <= i)[1]
        lines.append([ag, f"{SPEAKERS[m.group(1)]}: {said}"])
        nos.append(i)
    asks = {str(nos.index(no) + 1): q for no, q in ASKS}
    doc = {"source": {"title": "창원시의회 2024년도 행정사무감사 기획행정위원회 회의록 제2일 (기획조정실)", "date": "2024-06-13", "url": URL,
                      "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(), "turns": [FIRST, LAST],
                      "use": "지방의회에서 공개적으로 한 진술 (저작권법 제24조). 연속 구간 하나, 순서·말 그대로"},
           "edits": {"speakers": SPEAKERS, "inText": IN_TEXT, "removed": "PDF 쪽 머리·쪽 번호"},
           "series": "창원시의회 기획조정실 감사 (긴 실제 회의)",
           "meetings": [{"title": "2024 행정사무감사 기획조정실 (151줄)", "agendas": AGENDAS, "lines": lines, "asks": asks}]}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(len(lines), "줄", sum(len(t) for _, t in lines), "자, 질문", asks)


if __name__ == "__main__":
    main(sys.argv[1])
