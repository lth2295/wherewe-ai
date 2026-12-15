"""실제 회의 한 번 (로드맵 3-3 D, docs/REAL_MEETING.md): 창원시의회 회의록 PDF 에서 연속 구간 하나를 뽑아 E2E 실행기 대본으로 만든다.

  python wherewe/data/tools/make_real_changwon.py <받은 PDF 경로>
  → wherewe/data/real/changwon_20240613.json

- 원문: 창원시의회 2024년도 행정사무감사 기획행정위원회 회의록 제2일 (2024-06-13, 기획조정실 감사),
  https://council.changwon.go.kr/upload/minutes/pdf/p04/0000008822.pdf
- 지방의회에서 공개적으로 한 진술이라 저작권법 제24조로 이용한다. 한 사람의 진술만 모아 편집하지 않고, 여러 사람이 이어 말한
  연속 구간 하나를 순서 그대로 쓴다.
- 바꾼 것: 쪽 머리·쪽 번호(PDF 조판)를 지우고, 사람 이름은 역할로 바꾼다(발언자 표시와 발언 안의 이름). 말은 그대로 둔다.
- 모델을 부르지 않는다 (0원).
"""
import hashlib
import json
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
OUT = ROOT / "wherewe/data/real/changwon_20240613.json"
URL = "https://council.changwon.go.kr/upload/minutes/pdf/p04/0000008822.pdf"
FIRST, LAST = 206, 255                     # 회의록 발언 번호 (○ 로 시작하는 발언을 0 부터 센 것), 양끝 포함
SPEAKERS = {"위원장 김경수": "위원장", "김묘정 위원": "가 위원", "진형익 위원": "나 위원",
            "기획조정실장 류효종": "기획조정실장", "정책기획관 김태호": "정책기획관"}
IN_TEXT = {"김묘정 위원님": "가 위원님", "진형익 위원님": "나 위원님", "김헌일 위원님": "다 위원님", "진형익입니다": "나 위원입니다"}
PAGE_MARK = re.compile(r"\s*\d*\s*\(제134회-기획행정위원회행정사무감사-제2일\)\s*\d*\s*- \d+ -\s*")
# 안건은 회의록에 없다(감사는 피감사기관 하나). 화면의 안건 칸을 채우려고 구간의 이야깃거리로 나눈다 (회의록 발언 번호 기준)
AGENDAS = ["시정연구원 정원과 인건비", "의회 자료 제출", "성과포인트와 예산 자료 파일"]
AGENDA_OF = [(206, 0), (211, 1), (232, 2), (241, 1)]
# 실행 전에 정한 질문: (그 발언 뒤에 묻는다, 질문)
ASKS = [(240, "원본 파일 확인은 누가 하기로 했어?"), (244, "자료 제출 기한은 보통 며칠이야?")]


def turns(pdf):
    import pypdf
    r = pypdf.PdfReader(str(pdf))
    text = "\n".join(p.extract_text() or "" for p in r.pages)
    return [re.sub(r"\s+", " ", u).strip() for u in re.split(r"\n(?=○)", text)]


def main(pdf):
    pdf = pathlib.Path(pdf)
    sha = hashlib.sha256(pdf.read_bytes()).hexdigest()
    T = turns(pdf)
    lines = []
    for i in range(FIRST, LAST + 1):
        u = PAGE_MARK.sub(" ", T[i]).strip()
        m = re.match(r"○(위원장 \S+|\S+ 위원|\S+ \S+) (.*)", u)
        assert m and m.group(1) in SPEAKERS, (i, u[:40])
        said = m.group(2)
        for a, b in IN_TEXT.items():
            said = said.replace(a, b)
        assert not re.search(r"김경수|김묘정|진형익|류효종|김태호|김헌일", said), (i, said)
        ag = max((s, a) for s, a in AGENDA_OF if s <= i)[1]          # 그 발언 앞의 마지막 안건 시작
        lines.append({"no": i, "agenda": ag, "text": f"{SPEAKERS[m.group(1)]}: {said}"})
    doc = {
        "source": {"title": "창원시의회 2024년도 행정사무감사 기획행정위원회 회의록 제2일 (기획조정실)", "date": "2024-06-13",
                   "url": URL, "sha256": sha, "turns": [FIRST, LAST],
                   "use": "지방의회에서 공개적으로 한 진술 (저작권법 제24조). 연속 구간 하나, 순서·말 그대로"},
        "edits": {"speakers": SPEAKERS, "inText": IN_TEXT, "removed": "PDF 쪽 머리·쪽 번호"},
        "series": "창원시의회 기획행정위원회 (실제 회의)",
        "meetings": [{"title": "2024 행정사무감사 기획조정실", "agendas": AGENDAS,
                      "lines": [[ln["agenda"], ln["text"]] for ln in lines],
                      "asks": {str(no - FIRST + 1): q for no, q in ASKS}}],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(len(lines), "줄 →", OUT.relative_to(ROOT), "글자", sum(len(x["text"]) for x in lines))


if __name__ == "__main__":
    main(sys.argv[1])
