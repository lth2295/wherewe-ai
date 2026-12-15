"""실제 회의 두 개로 회의 사이 기억 (docs/REAL_MEETING.md 8절): 창원시의회 기획행정위원회 행정사무감사의 도서관사업소 감사
2023년(회의 1)과 2024년(회의 2)에서 이어지는 구간을 뽑아 E2E 실행기 대본으로 만든다. 모델을 부르지 않는다 (0원).

  python wherewe/data/tools/make_real_changwon_library.py <2023 PDF> <2024 PDF>
  → wherewe/data/real/changwon_library_2023_2024.json

- 2023-06-14 제125회 행정사무감사 제3일 https://council.changwon.go.kr/upload/minutes/pdf/p04/0000008346.pdf
- 2024-06-14 제134회 행정사무감사 제3일 https://council.changwon.go.kr/upload/minutes/pdf/p04/0000008852.pdf
- 지방의회에서 공개적으로 한 진술(저작권법 제24조). 여러 사람이 이어 말한 연속 구간을 순서 그대로 쓴다.
- 바꾼 것: PDF 쪽 머리를 지우고 사람 이름을 역할로. 같은 직위라도 두 해에 사람이 다를 수 있다(역할로만 적음).
"""
import hashlib
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
OUT = ROOT / "wherewe/data/real/changwon_library_2023_2024.json"
PAGE_MARK = re.compile(r"\s*\d*\s*\(제1\d\d회-기획행정위원회행정사무감사-제3일\)\s*\d*\s*- \d+ -\s*")
SPEAKERS = {"위원장 김경수": "위원장", "김상현 위원": "가 위원", "문순규 위원": "나 위원",
            "진해도서관과장 강문선": "진해도서관과장", "진해도서관과장 박경란": "진해도서관과장",
            "성산도서관과장 박경란": "성산도서관과장", "성산도서관과장 강문선": "성산도서관과장",
            "마산합포도서관과장 정진성": "마산합포도서관과장", "의창도서관과장 오미숙": "의창도서관과장"}
IN_TEXT = {"김상현 위원님": "가 위원님", "김헌일 위원님": "다 위원님"}
NAMES = re.compile(r"김경수|김상현|문순규|강문선|박경란|정진성|오미숙|김헌일")
MEETINGS = [
    {"title": "2023 행정사무감사 도서관사업소", "url": "https://council.changwon.go.kr/upload/minutes/pdf/p04/0000008346.pdf",
     "date": "2023-06-14", "agendas": ["상호대차 택배 서비스", "진해 스마트도서관"],
     "ranges": [(475, 486, 0), (648, 668, 1)], "asks": []},
    {"title": "2024 행정사무감사 도서관사업소", "url": "https://council.changwon.go.kr/upload/minutes/pdf/p04/0000008852.pdf",
     "date": "2024-06-14", "agendas": ["학교도서관 상호대차", "진해 스마트도서관"],
     "ranges": [(189, 201, 0), (202, 216, 1)],
     # (그 발언 뒤에 묻는다, 질문) 실행 전에 정함. 화면 날짜가 두 회의 모두 실행한 날이라 "작년" 대신 "지난 감사"로 묻는다
     "asks": [(191, "지난 감사에서 상호대차 얘기 뭐가 나왔었지?"), (205, "지난 감사 때 스마트도서관 이용 늘리려고 뭘 한다고 했었지?"),
              (214, "지난 감사 때 진해루 스마트도서관 하루 평균 이용자가 몇 명이었지?")]},
]


def turns(pdf):
    import pypdf
    r = pypdf.PdfReader(str(pdf))
    text = "\n".join(p.extract_text() or "" for p in r.pages)
    return [re.sub(r"\s+", " ", u).strip() for u in re.split(r"\n(?=○)", text)]


def main(pdf23, pdf24):
    out = []
    shas = []
    for m, pdf in zip(MEETINGS, (pdf23, pdf24)):
        pdf = pathlib.Path(pdf)
        shas.append(hashlib.sha256(pdf.read_bytes()).hexdigest())
        T = turns(pdf)
        lines, nos = [], []
        for first, last, ag in m["ranges"]:
            for i in range(first, last + 1):
                u = PAGE_MARK.sub(" ", T[i]).strip()
                mm = re.match(r"○(위원장 \S+|\S+ 위원|\S+ \S+) (.*)", u)
                assert mm and mm.group(1) in SPEAKERS, (m["date"], i, u[:40])
                said = mm.group(2)
                for a, b in IN_TEXT.items():
                    said = said.replace(a, b)
                said = re.sub(r"(과장|소장|위원장)\s*(강문선|박경란|정진성|오미숙|김경수)", r"\1", said)   # 자기소개 "과장 강문선입니다"
                assert not NAMES.search(said), (m["date"], i, said)
                lines.append([ag, f"{SPEAKERS[mm.group(1)]}: {said}"])
                nos.append(i)
        asks = {str(nos.index(no) + 1): q for no, q in m["asks"]}
        out.append({"title": m["title"], "agendas": m["agendas"], "lines": lines, "asks": asks,
                    "source": {"url": m["url"], "date": m["date"], "turns": [list(r[:2]) for r in m["ranges"]]}})
    doc = {"source": {"title": "창원시의회 기획행정위원회 행정사무감사 도서관사업소 (2023·2024)", "sha256": shas,
                      "use": "지방의회에서 공개적으로 한 진술 (저작권법 제24조). 연속 구간, 순서·말 그대로"},
           "edits": {"speakers": SPEAKERS, "inText": IN_TEXT, "removed": "PDF 쪽 머리·쪽 번호"},
           "series": "창원시의회 도서관사업소 감사 (실제 회의 둘)", "meetings": out}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for m in out:
        print(m["title"], len(m["lines"]), "줄", sum(len(t) for _, t in m["lines"]), "자, 질문", m["asks"])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
