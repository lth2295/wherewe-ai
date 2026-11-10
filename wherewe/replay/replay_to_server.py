"""합성 회의 하나를 '떠 있는 WhereWe 서버'에 HTTP 로 흘려보낸다. (replay_meeting.py 는 서버 없이 같은 일을 프로세스 안에서 한다)

준비: 서버를 띄운다.  BACKEND_BASE_URL 은 서버 자신의 주소로 둔다 (팀 서버가 만든 결과를 이 서버가 받아 DB 에 쌓게)
  python -m wherewe.db.migrate
  LLM_PROVIDER=echo BACKEND_BASE_URL=http://127.0.0.1:8000 uvicorn wherewe.api.app:app --port 8000
실행 (저장소 맨 위 폴더에서):
  python wherewe/replay/replay_to_server.py A1                  # 기본 주소 http://127.0.0.1:8000
  python wherewe/replay/replay_to_server.py A1 --base http://127.0.0.1:8001

하는 일: 회의 만들기 → 발언 저장 → 시작 알림 → 안건 목록 → 10초 단위 줄 묶음 → 종료 알림, 팀 서버가 다 처리할 때까지 기다린 뒤
DB 에 쌓인 보드 버전을 보여준다. 모델 호출 여부는 서버의 LLM_PROVIDER 가 정한다 (echo 면 비용 0).
"""
import argparse, json, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import httpx
from wherewe.replay.replay_meeting import SYN, MIDS, load_lines, batches


def wait_idle(cl, base, mid, timeout=300):
    """팀 서버 대기열이 비고 한 번 더 확인해도 비어 있을 때까지."""
    t0, quiet = time.time(), 0
    while time.time() - t0 < timeout:
        st = cl.get(f"{base}/internal/meetings/{mid}/status").json()
        quiet = quiet + 1 if st["queued"] == 0 else 0
        if quiet >= 3:
            return st
        time.sleep(0.5)
    raise SystemExit("대기열이 비지 않음 (시간 초과)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("meeting", choices=sorted(MIDS))
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    a = ap.parse_args()
    base = a.base.rstrip("/")
    lab = json.load(open(SYN / f"{a.meeting}.labels.json", encoding="utf-8"))["meeting"]
    lines = load_lines(a.meeting, True)
    ag = json.load(open(SYN / "agendas" / f"{a.meeting}.agendas.json", encoding="utf-8"))

    with httpx.Client(timeout=60) as cl:
        r = cl.post(f"{base}/wherewe/meetings", json={"title": lab.get("title") or lab.get("topic") or f"{a.meeting} 합성 회의",
                                                      "series": a.meeting[0], "meetingDate": lab["date"]})
        r.raise_for_status()
        mid = r.json()["id"]
        for i in range(0, len(lines), 500):
            part = [{k: ln[k] for k in ("seq", "text", "startMs", "endMs")} for ln in lines[i:i + 500]]
            cl.post(f"{base}/wherewe/meetings/{mid}/utterances", json={"lines": part}).raise_for_status()

        ev = lambda name, at: cl.post(f"{base}/internal/meetings/{mid}/events",
                                      json={"meetingId": mid, "event": name, "atMs": at, "wall": "2026-10-02T19:00:00.000+09:00"})
        ev("start", 0).raise_for_status()
        cl.put(f"{base}/internal/meetings/{mid}/agendas",
               json={"meetingId": mid, "version": 1, "attendees": ag["attendees"], "agendas": ag["agendas"]}).raise_for_status()
        bs = batches(mid, lines)
        for b in bs:
            cl.post(f"{base}/internal/meetings/{mid}/batches", json=b).raise_for_status()
            wait_idle(cl, base, mid)
        ev("end", lines[-1]["endMs"] + 1000).raise_for_status()
        st = wait_idle(cl, base, mid)
        time.sleep(2.5)                                  # 팀 publisher 가 마지막 보드를 보내는 시간 (보드는 1초에 한 번)
        m = cl.get(f"{base}/wherewe/meetings/{mid}").json()
        board = cl.get(f"{base}/wherewe/meetings/{mid}/board")

    print(f"회의 {mid}: 줄 {len(lines)}개, 묶음 {len(bs)}개 재생")
    print("팀 서버 상태:", {k: st.get(k) for k in ("status", "lastBatch", "errors", "llmCalls")})
    print("DB 에 쌓인 보드 버전:", m["boards"])
    if board.status_code == 200:
        agendas = board.json()["board"].get("agendas") or []
        print(f"안건 보드: 안건 {len(agendas)}개 (version {board.json()['version']})")
    else:
        print("안건 보드: 아직 없음", board.status_code)


if __name__ == "__main__":
    main()
