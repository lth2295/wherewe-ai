"""[도움 안 됨] 반영(docs/ALERT_FEEDBACK.md)을 받아 둔 실제 회의 알림에 대어 본다. 개발 DB 를 읽기만 한다. 모델 호출 없음 (0원).

  python -m wherewe.eval.alert_feedback_check     → wherewe/eval/results/alert_feedback_check.json

- 진행자가 알림이 뜬 지 10초 뒤에 [도움 안 됨]을 눌렀다고 놓고, 서버와 같은 규칙(store.QUIET_AFTER)으로
  회의 중 카드에 뜬 알림 / 조용히 둔 알림 / ② 에서 빠지는 알림을 센다.
- 회의 27 (151줄 질의응답 회의, REAL_MEETING.md 10절)의 알림 나눔은 9-6 의 판단(LLM 초안, 사용자 확정 전)을 알림 번호에 옮긴 것이다.
  태도 3개(계속 소통·자료 제공 원칙 협조·의원별 자료 관리), 애매 2개(예산부서와 방식 논의·성과포인트 챙기기), 나머지는 구체적 후속 조치.
- E2E 12회째 회의 28·29 는 해커톤 대본이라 나눔 없이 수만 센다.
"""
import json
import os
import pathlib
from datetime import timedelta

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "wherewe/eval/results/alert_feedback_check.json"
PRESS_AFTER = timedelta(seconds=10)
LABEL_27 = {80: "태도", 81: "태도", 82: "태도", 74: "애매", 78: "애매"}      # 그 밖은 구체


def replay(alerts, pressed_ids, quiet_after):
    """alerts: [(id, kind, created_at)] 생긴 순서. pressed_ids: 진행자가 누른 알림. 서버 store.list_alerts 의 quiet 규칙과 같다."""
    press = {i: t + PRESS_AFTER for i, k, t in alerts if i in pressed_ids}
    out = []
    for i, k, t in alerts:
        before = sum(1 for j, kj, tj in alerts if j != i and kj == k and j in press and press[j] < t)
        out.append({"id": i, "kind": k, "quiet": before >= quiet_after, "pressed": i in press})
    return out


def scenario(name, alerts, pressed, labels):
    from wherewe.api.store import QUIET_AFTER
    rows = replay(alerts, pressed, QUIET_AFTER)
    lab = lambda i: labels.get(i, "구체") if labels is not None else None
    quiet = [r["id"] for r in rows if r["quiet"]]
    return {"scenario": name, "pressed": sorted(pressed), "alerts": len(rows),
            "cards": sum(1 for r in rows if not r["quiet"]), "quiet": quiet,
            "quietByLabel": None if labels is None else {x: sum(1 for i in quiet if lab(i) == x) for x in ("구체", "애매", "태도")},
            "toReview": sum(1 for r in rows if not r["pressed"]), "droppedFromReview": sorted(pressed),
            "droppedByLabel": None if labels is None else [lab(i) for i in sorted(pressed)]}


def main():
    import psycopg
    out = []
    with psycopg.connect(os.environ["RAG_DATABASE_URL"]) as c:
        get = lambda mid: [(i, k, t) for i, k, t in c.execute(
            "SELECT id, kind, created_at FROM wherewe_alerts WHERE meeting_id = %s ORDER BY created_at, id", (mid,)).fetchall()]
        a27 = get(27)
        miss = [i for i, k, _ in a27 if k == "missing_owner_or_due"]
        att = [i for i in miss if LABEL_27.get(i) == "태도"]
        out.append(scenario("27 S-a 처음 나온 담당·기한 알림 둘", a27, set(miss[:2]), LABEL_27))
        out.append(scenario("27 S-b 태도 표현 중 처음 둘", a27, set(att[:2]), LABEL_27))
        for mid in (28, 29):
            a = get(mid)
            m = [i for i, k, _ in a if k == "missing_owner_or_due"]
            out.append(scenario(f"{mid} 처음 나온 담당·기한 알림 둘 (E2E 12회째)", a, set(m[:2]), None))
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for r in out:
        print(f"{r['scenario']}: 알림 {r['alerts']} → 카드 {r['cards']}, 조용히 {len(r['quiet'])} {r['quietByLabel'] or ''}, "
              f"② 에서 빠짐 {r['droppedFromReview']} {r['droppedByLabel'] or ''}")
    print("→", OUT.relative_to(ROOT))


if __name__ == "__main__":
    main()
