"""검색 평가 v2 질문을 만든다 → wherewe/data/synthetic/questions_retrieval.json

질문·정답은 아래 표에 직접 적는다. 이 스크립트는 정답 번호가 라벨·대본에 실제로 있는지 확인하고,
정답이 있는 회의로 dev / final 을 정한다 (기준: wherewe/docs/RETRIEVAL_EVAL.md).

실행: python wherewe/data/tools/make_retrieval_questions.py
"""
import json, pathlib, re

SYN = pathlib.Path(__file__).resolve().parents[1] / "synthetic"
DEV = {"A1", "A2", "A3", "B1"}
SERIES = {"A": ["A1", "A2", "A3", "A4", "A5", "A6"], "B": ["B1", "B2", "B3", "B4"]}

# (번호, 분류, 시리즈, 질문, 정답들, 최신)  최신은 V 만. N 은 정답 없이 split 을 직접 적는다
Q = [
    # ── P 말바꿈 ──
    ("R001", "P", "A", "어떤 사람들을 겨냥한 앱이야?", ["D01"], None),
    ("R002", "P", "A", "처음 버전 범위에 뭐가 들어가?", ["D02"], None),
    ("R003", "P", "A", "PC 버전은 언제 나와?", ["D03"], None),
    ("R004", "P", "A", "구글이나 애플 계정으로도 들어올 수 있어?", ["D04"], None),
    ("R005", "P", "A", "참석 체크는 사람이 직접 눌러야 해?", ["D05"], None),
    ("R006", "P", "A", "모임 그룹 하나에 기본으로 몇 명까지 받아?", ["D06"], None),
    ("R007", "P", "A", "장소 고르는 화면에는 어느 회사 지도를 붙여?", ["D08"], None),
    ("R008", "P", "A", "도착했다고 판정하는 범위가 어떻게 돼?", ["D09"], None),
    ("R009", "P", "B", "회원들한테 돈은 얼마씩 걷어?", ["DB02"], None),
    ("R010", "P", "B", "다음에 읽을 책은 누가 골라?", ["DB03"], None),
    ("R011", "P", "A", "새로 만든 크루는 다른 사람한테도 보여?", ["D11"], None),
    ("R012", "P", "A", "화면 색상 체계는 어떻게 다루기로 했지?", ["D12"], None),
    ("R013", "P", "A", "위치가 안 잡혀서 출석이 안 되면 어떻게 해?", ["D13"], None),
    ("R014", "P", "A", "안내성 푸시를 보내는 시간대가 정해져 있어?", ["D14"], None),
    ("R015", "P", "A", "모임 카드가 먼저 나오는 안이랑 지도가 큰 안 중 뭐로 했어?", ["D15"], None),
    ("R016", "P", "A", "시범 운영은 몇 팀이랑 얼마 동안 해?", ["D16"], None),
    ("R017", "P", "A", "테스트 참가자 의견은 어떻게 모아?", ["D17"], None),
    ("R018", "P", "B", "처음 읽는 책 장르가 뭐야?", ["DB04"], None),
    ("R019", "P", "B", "모임 끝나고 소감은 어디에 남겨?", ["DB05"], None),
    ("R020", "P", "B", "신규 멤버 충원 주기가 어떻게 돼?", ["DB06"], None),
    ("R021", "P", "B", "감상문 잘 쓴 사람한테 상품 있어?", ["DB07"], None),
    ("R022", "P", "B", "신입은 몇 명까지 받기로 했어?", ["DB09"], None),
    ("R023", "P", "B", "모집 글은 어디에 홍보해?", ["DB10"], None),
    # ── O 담당·기한 ──
    ("R030", "O", "A", "출석 기록을 어떻게 저장할지 설계는 누가 하고 언제까지야?", ["T13"], None),
    ("R031", "O", "A", "경쟁 서비스 조사 마감이 언제였지?", ["T01"], None),
    ("R032", "O", "B", "회비 받을 통장은 누가 만들어?", ["TB02"], None),
    ("R033", "O", "A", "앱 마켓 출시 준비는 누가 언제까지 해?", ["T28"], None),
    ("R034", "O", "A", "에러 기록 모으는 건 누가 맡았어?", ["T25"], None),
    ("R035", "O", "A", "베타에 참여할 팀 모아 오는 건 누구 담당이야?", ["T23"], None),
    ("R036", "O", "B", "신청서 양식은 누가 만들어?", ["TB10"], None),
    ("R037", "O", "B", "책 선물 비용은 누가 알아보기로 했어?", ["TB07"], None),
    ("R038", "O", "A", "아직 담당자 없이 남아 있는 일이 있어?", ["T26"], None),
    # ── M 묶기 ──
    ("R040", "M", "A", "첫 회의에서 나눠 맡은 일 전부 알려줘", ["T01", "T02", "T03", "T04"], None),
    ("R041", "M", "A", "10월 16일까지 해야 했던 일이 뭐였지?", ["T05", "T07", "T08"], None),
    ("R042", "M", "B", "독서 모임 첫 회의에서 정한 할 일 다 알려줘", ["TB01", "TB02", "TB03"], None),
    ("R043", "M", "A", "민지가 맡은 시안 작업 전부 알려줘", ["T07", "T12", "T15", "T21"], None),
    ("R044", "M", "A", "11월 13일까지 끝내야 하는 일 다 알려줘", ["T23", "T24", "T25"], None),
    ("R045", "M", "B", "11월 13일까지 해야 하는 일 다 알려줘", ["TB06", "TB09", "TB10", "TB11"], None),
    ("R046", "M", "B", "도윤이 맡았던 일 전부 알려줘", ["TB02", "TB07"], None),
    # ── V 바뀐 것·최신 ──
    ("R050", "V", "A", "크루 정원 기본값 30명으로 바꿨지?", ["D06", "A3-u037"], "A3-u037"),
    ("R051", "V", "A", "인터뷰 질문지 정리 담당 정해졌어?", ["T04", "A2-u007", "A2-u008"], "A2-u008"),
    ("R052", "V", "A", "출석 반경 조사는 결국 어떻게 됐어?", ["T06", "D09"], "D09"),
    ("R053", "V", "A", "크루 운영자 인터뷰 일정 잡혔어?", ["T08", "A3-u005"], "A3-u005"),
    ("R054", "V", "A", "첫 화면에서 꼭 가입부터 해야 해?", ["D10", "D20"], "D20"),
    ("R055", "V", "B", "독서 모임은 얼마마다 만나?", ["DB01", "DB08"], "DB08"),
    ("R056", "V", "A", "푸시 알림은 얼마나 자주 보내?", ["D07", "D14", "D18"], "D18"),
    ("R057", "V", "A", "출석 반경은 베타 때 바꿨어?", ["D09", "D19"], "D19"),
    ("R058", "V", "A", "가입 이탈 지표 정의는 어떻게 됐어?", ["T17", "T22", "A6-u004"], "A6-u004"),
    ("R059", "V", "A", "푸시 발송 주기 후보 정리 끝났어?", ["T09", "A4-u005"], "A4-u005"),
    ("R060", "V", "B", "책 투표 양식은 결국 누가 만들었어?", ["TB03", "B2-u005"], "B2-u005"),
    ("R061", "V", "B", "신입 모집 공지 쓸 사람 정해졌어?", ["TB06", "B4-u021"], "B4-u021"),
    ("R062", "V", "A", "푸시 반응 공유 방식 정리는 끝났어?", ["T20", "A6-u005"], "A6-u005"),
    ("R063", "V", "A", "컬러 토큰 정리 다 됐어?", ["T14", "A5-u002"], "A5-u002"),
    # ── W 이유·논의 ──
    ("R070", "W", "A", "대학생 동아리는 왜 대상에서 뺐어?", ["A1-u012", "A1-u013"], None),
    ("R071", "W", "A", "랭킹 기능은 왜 미뤘지?", ["A1-u027"], None),
    ("R072", "W", "A", "채팅을 안 넣기로 한 이유가 뭐였어?", ["A1-u030"], None),
    ("R073", "W", "A", "자체 회원가입 대신 카카오로 한 이유는?", ["A2-u011", "A2-u012"], None),
    ("R074", "W", "A", "QR 출석은 왜 안 하기로 했어?", ["A2-u025"], None),
    ("R075", "W", "A", "반경을 50미터로 안 한 이유는?", ["A3-u008", "A3-u009"], None),
    ("R076", "W", "A", "구글 지도 대신 네이버를 고른 이유는?", ["A3-u017", "A3-u018", "A3-u019"], None),
    ("R077", "W", "A", "애플 로그인은 어떻게 하기로 했어?", ["A2-u015", "A2-u017"], None),
    ("R078", "W", "B", "처음에 격주로 모이기로 한 이유가 뭐였어?", ["B1-u006"], None),
    ("R079", "W", "B", "회비를 월 단위로 걷는 이유는?", ["B1-u018"], None),
    ("R080", "W", "A", "회원가입을 첫 화면에 두기로 한 이유는?", ["A4-u009", "A4-u010", "A4-u011"], None),
    ("R081", "W", "A", "크루 공개 범위 기본을 공개로 한 이유는?", ["A4-u018", "A4-u019"], None),
    ("R082", "W", "A", "첫 화면 시안을 B안으로 고른 이유가 뭐야?", ["A5-u009", "A5-u010"], None),
    ("R083", "W", "A", "수동 확인 버튼은 왜 필요했어?", ["A5-u015"], None),
    ("R084", "W", "A", "공지 푸시를 오전 8시, 오후 6시로 정한 이유는?", ["A5-u023", "A5-u024"], None),
    ("R085", "W", "A", "베타를 다섯 곳으로 한 이유는?", ["A6-u007"], None),
    ("R086", "W", "A", "베타 기간을 2주로 잡은 이유는?", ["A6-u008"], None),
    ("R087", "W", "A", "둘러보기를 허용하자고 한 이유는?", ["A6-u036"], None),
    ("R088", "W", "B", "신입을 수시로 안 받는 이유는?", ["B3-u008", "B3-u009"], None),
    ("R089", "W", "B", "모임을 매주로 바꾼 이유는?", ["B3-u024", "B3-u025"], None),
    ("R090", "W", "B", "모집 정원을 12명으로 한 이유는?", ["B4-u005", "B4-u006"], None),
    ("R091", "W", "B", "인스타에도 모집 공지를 올리는 이유는?", ["B4-u016"], None),
    ("R092", "W", "A", "앱 이름은 정했어?", ["A1-u066", "A1-u067", "A2-u058", "A2-u059", "A4-u048", "A4-u049",
                                               "A6-u059", "A6-u060", "A6-u061"], None),
    ("R093", "W", "A", "베타 끝나고 사용자 인터뷰 하기로 했어?", ["A6-u022", "A6-u025"], None),
    ("R094", "W", "B", "후기 우수자 책 증정 비용은 회비로 감당돼?", ["B3-u018", "B3-u019", "B3-u020"], None),
    ("R095", "W", "B", "신청자가 정원보다 많으면 어떻게 뽑아?", ["B4-u027", "B4-u028"], None),
    # ── N 없음 (split 직접) ──
    ("R100", "N", "A", "앱에 광고는 넣기로 했어?", [], "dev"),
    ("R101", "N", "A", "다크 모드 지원하기로 했어?", [], "dev"),
    ("R102", "N", "B", "독서 모임 온라인으로도 참여할 수 있어?", [], "dev"),
    ("R103", "N", "A", "베타 크루한테 기념품 주기로 했어?", [], "final"),
    ("R104", "N", "A", "서버는 AWS 쓰기로 했어?", [], "final"),
    ("R105", "N", "B", "독서 모임 회칙은 누가 쓰기로 했어?", [], "final"),
    ("R106", "N", "B", "연말에 엠티 가기로 했어?", [], "final"),
]


def main():
    items, utts = {}, set()
    for s, ms in SERIES.items():
        for m in ms:
            lab = json.load(open(SYN / f"{m}.labels.json", encoding="utf-8"))
            for it in lab["decisions"] + lab["action_items"]:
                items[it["id"]] = m
            for line in open(SYN / f"{m}.script.jsonl", encoding="utf-8"):
                utts.add(json.loads(line)["id"])
    out, seen = [], set()
    for qid, cat, series, text, gold, extra in Q:
        assert qid not in seen, qid
        seen.add(qid)
        where = set()
        for g in gold:
            if re.fullmatch(r"[A-B]\d-u\d{3}", g):
                assert g in utts, (qid, g)
                m = g.split("-")[0]
            else:
                assert g in items, (qid, g)
                m = items[g]
            assert m[0] == series, (qid, g, "다른 시리즈")
            where.add(m)
        if cat == "N":
            assert not gold and extra in ("dev", "final"), qid
            split, latest = extra, None
        else:
            assert gold, qid
            split = "dev" if where <= DEV else "final"
            latest = extra
            assert (cat == "V") == (latest is not None), qid
            assert latest is None or latest in gold, qid
        out.append({"id": qid, "split": split, "category": cat, "series": series, "question": text,
                    "gold": gold, "latest": latest})
    doc = {
        "version": "retrieval-v2",
        "status": "confirmed",
        "confirmed_by": "lth2295 (Claude 초안 검토·승인)",
        "confirmed_at": "2026-12-07",
        "note": "전부 가상 데이터. 기준은 wherewe/docs/RETRIEVAL_EVAL.md. 질문은 시리즈가 끝난 뒤 묻고, 범위는 같은 시리즈 회의 전체",
        "categories": {"P": "말바꿈", "O": "담당·기한", "M": "묶기", "V": "바뀐 것·최신", "W": "이유·논의", "N": "없음"},
        "questions": out,
    }
    path = SYN / "questions_retrieval.json"
    with open(path, "w", encoding="utf-8") as f:
        f.write("{\n")
        for k in ("version", "status", "confirmed_by", "confirmed_at", "note", "categories"):
            f.write(f"  {json.dumps(k)}: {json.dumps(doc[k], ensure_ascii=False)},\n")
        f.write('  "questions": [\n')
        f.write(",\n".join("    " + json.dumps(q, ensure_ascii=False) for q in out))
        f.write("\n  ]\n}\n")
    from collections import Counter
    c = Counter((q["split"], q["category"]) for q in out)
    for sp in ("dev", "final"):
        print(sp, sum(v for (s, _), v in c.items() if s == sp), {k: v for (s, k), v in sorted(c.items()) if s == sp})
    print("→", path)


if __name__ == "__main__":
    main()
