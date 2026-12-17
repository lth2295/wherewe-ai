"""긴 실제 회의 하나 (docs/LONG_MEETING_ASK.md): 창원시의회 2024 행정사무감사 기획행정위원회 제2일의 오전 감사(발언 105~462,
점심 휴정 전까지 끊김 없는 한 회의)를 대본으로 만든다. 질문 답변이 회의 전체를 넣는 구조가 긴 회의에서 버티는지 재는 데 쓴다. 모델 호출 없음 (0원).

  python wherewe/data/tools/make_real_changwon_session.py <받은 PDF 경로>
  → wherewe/data/real/changwon_20240613_session.json

- 원문·이용 근거·바꾼 것은 make_real_changwon.py 와 같다 (쪽 머리 지움, 사람 이름은 역할로).
- 안건은 위원장이 다음 위원에게 질의를 넘기는 발언으로 나눈 위원별 질의 덩어리.
"""
import hashlib
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from make_real_changwon import PAGE_MARK, URL, turns   # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[3]
OUT = ROOT / "wherewe/data/real/changwon_20240613_session.json"
FIRST, LAST = 105, 462
MEMBERS = {"김묘정": "가", "진형익": "나", "김헌일": "다", "문순규": "라", "김미나": "마", "이우완": "바", "김영록": "사", "이천수": "아",
           "김상현": "자", "안상우": "차"}
STAFF = {"위원장 김경수": "위원장", "기획조정실장 류효종": "기획조정실장", "정책기획관 김태호": "정책기획관",
         "예산담당관 정양숙": "예산담당관", "세정과장 조영완": "세정과장"}
OTHER = re.compile(r"김경수|류효종|김태호|정양숙|조영완|전홍표")
EXTRA = {"전홍표 의원": "다른 의원"}          # 위원회 밖 의원 (발언 안에서만 나옴)


def speaker(label):
    if label in STAFF:
        return STAFF[label]
    m = re.fullmatch(r"(\S+) 위원", label)
    assert m and m.group(1) in MEMBERS, label
    return f"{MEMBERS[m.group(1)]} 위원"


def scrub(said):
    for a, b in EXTRA.items():
        said = said.replace(a, b)
    for n, r in MEMBERS.items():
        said = re.sub(n + r"(?= ?위원)", f"{r} ", said).replace(n + "입니다", f"{r} 위원입니다").replace(n, f"{r} 위원")
    said = re.sub(r"(실장|기획관|담당관|과장|위원장)\s*(" + OTHER.pattern + ")", r"\1", said)
    return re.sub(r"  +", " ", said)


def main(pdf):
    pdf = pathlib.Path(pdf)
    T = turns(pdf)
    lines, nos, agenda, names = [], [], 0, []
    for i in range(FIRST, LAST + 1):
        u = PAGE_MARK.sub(" ", T[i]).strip()
        m = re.match(r"○(위원장 \S+|\S+ 위원|\S+ \S+) (.*)", u)
        assert m, (i, u[:40])
        sp, said = speaker(m.group(1)), scrub(m.group(2))
        assert not OTHER.search(said) and not re.search("|".join(MEMBERS), said), (i, said[:80])
        if sp == "위원장" and re.search(r"위원님? 질의해 주시기 바랍니다", said):
            agenda += 1
        lines.append([agenda, f"{sp}: {said}"])
        nos.append(i)
    agendas = [f"질의 {k + 1}" for k in range(agenda + 1)]
    doc = {"source": {"title": "창원시의회 2024년도 행정사무감사 기획행정위원회 회의록 제2일 (오전, 기획조정실·예산담당관)", "date": "2024-06-13",
                      "url": URL, "sha256": hashlib.sha256(pdf.read_bytes()).hexdigest(), "turns": [FIRST, LAST],
                      "use": "지방의회에서 공개적으로 한 진술 (저작권법 제24조). 연속 구간 하나, 순서·말 그대로"},
           "edits": {"members": MEMBERS, "staff": STAFF, "inText": EXTRA, "removed": "PDF 쪽 머리·쪽 번호"},
           "series": "창원시의회 오전 감사 (긴 실제 회의)",
           "meetings": [{"title": "2024 행정사무감사 오전 (358줄)", "agendas": agendas, "lines": lines, "asks": {}}]}
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(len(lines), "줄", sum(len(t) for _, t in lines), "자, 안건", len(agendas))


if __name__ == "__main__":
    main(sys.argv[1])
