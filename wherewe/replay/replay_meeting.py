"""합성 회의 대본 하나를 팀 파이프라인(server.service.Registry)에 흘려 안건 보드를 얻는다.

실행 (저장소 맨 위 폴더에서):
  python wherewe/replay/replay_meeting.py A1                      # 모델을 안 부르는 시험 (echo, 비용 0)
  python wherewe/replay/replay_meeting.py A1 --provider openai    # 실제 호출 (돈 듦). 호출 상한은 아래 CAPS

하는 일: 대본(발언+시각) → 팀 입력 형식의 줄 묶음(10초마다 1개)과 안건 목록, 시작/끝 알림 → Registry 에 넣는다.
팀 서버가 백엔드로 보내는 PUT(안건 보드, 안건 분류, 요약)을 그 자리에서 받아 파일로 저장한다.
결과: out/replay/<회의>/  boards.jsonl(받은 순서대로 전부) · final_board.json · status.json(호출 수 등, 전사 내용 없음)

가정(바꾸고 싶으면 --no-backchannel): 짧은 맞장구("네.", "좋아요.")는 음성인식이 kind="backchannel" 로 표시해 준다고 본다.
팀 상태 판정은 맞장구를 앞 줄의 안건에 붙여 합의 표현으로 읽는다 (agenda_status.py).
"""
import argparse, json, os, re, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
SYN = ROOT / "wherewe" / "data" / "synthetic"
MIDS = {"A1": 101, "A2": 102, "A3": 103, "A4": 104, "A5": 105, "A6": 106, "B1": 201, "B2": 202, "B3": 203, "B4": 204,
        "C1": 301, "C2": 302, "C3": 303, "C4": 304, "D1": 401, "D2": 402, "D3": 403, "D4": 404,
        "E1": 501, "E2": 502, "E3": 503, "E4": 504, "F1": 601, "F2": 602, "F3": 603, "F4": 604,
        "G1": 701, "G2": 702, "G3": 703, "G4": 704, "H1": 801, "H2": 802, "H3": 803, "H4": 804}
# 이번 회의에서 쓸 모델 호출 상한 (구성요소별). 합계가 이 회의에서 쓸 수 있는 최대 호출 수다
CAPS = {"MAX_CALLS_PER_MEETING": 1,                 # 회의 중 요약: 보드에 안 쓰이므로 최소로
        "MAX_CLASSIFY_CALLS_PER_MEETING": 40, "MAX_AGENDA_SUMMARY_CALLS_PER_MEETING": 20,
        "MAX_AGENDA_STATUS_CALLS_PER_MEETING": 30, "MAX_AGENDA_OPINION_CALLS_PER_MEETING": 15,
        "MAX_AGENDA_TODO_CALLS_PER_MEETING": 15, "MAX_AGENDA_OFFTOPIC_CALLS_PER_MEETING": 3}
BACKCHANNEL = re.compile(r"^(네+|예|응|맞아요|좋아요|저도요|그래요|알겠어요|알겠습니다|넵|오케이)[.!]*$")


def load_lines(meeting, backchannel):
    rows = [json.loads(l) for l in open(SYN / f"{meeting}.script.jsonl", encoding="utf-8") if '"speaker"' in l]
    out = []
    for i, r in enumerate(rows):
        m, s = r["t"].split(":")[-2:]
        start = (int(m) * 60 + int(s)) * 1000
        nxt = (lambda x: (int(x[-2]) * 60 + int(x[-1])) * 1000)(rows[i + 1]["t"].split(":")) if i + 1 < len(rows) else start + 5000
        end = min(nxt - 200, start + max(1500, len(r["text"]) * 220))
        kind = "backchannel" if backchannel and BACKCHANNEL.match(r["text"].strip()) else None   # 맞장구는 말 부분으로 판단 (G 도 F 와 같은 가정)
        text = f"{r['speaker']}: {r['text']}" if meeting[0] >= "G" else r["text"]           # G 부터 서버가 받는 "이름: 말" (SERIES_G_EVAL.md 3-1절)
        out.append({"id": r["id"], "seq": i + 1, "startMs": start, "endMs": max(end, start + 500), "text": text,
                    "kind": kind, "lowConfidence": False, "recovered": False, "manual": False})
    return out


def batches(mid, lines, window_ms=10_000):
    n, i, out = 0, 0, []
    last = lines[-1]["endMs"]
    t = 0
    while t <= last:
        t += window_ms
        n += 1
        part = []
        while i < len(lines) and lines[i]["startMs"] < t:
            part.append({k: v for k, v in lines[i].items() if k != "id"})
            i += 1
        out.append({"meetingId": mid, "batch": n, "lines": part, "edits": []})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("meeting", choices=sorted(MIDS))
    ap.add_argument("--provider", default="echo", choices=["echo", "openai"])
    ap.add_argument("--no-backchannel", action="store_true")
    ap.add_argument("--out", default=str(ROOT / "out" / "replay"))
    a = ap.parse_args()
    mid = MIDS[a.meeting]

    env = dict(os.environ)
    env.update({k: str(v) for k, v in CAPS.items()})
    env["LLM_PROVIDER"] = a.provider
    if a.provider == "openai":
        env["LLM_MODEL"] = os.environ.get("RAG_LLM_MODEL", "")
        if not env["LLM_MODEL"] or not env.get("OPENAI_API_KEY"):
            sys.exit("RAG_LLM_MODEL 과 OPENAI_API_KEY 가 필요함 (.env)")
        print(f"실제 호출 모드: 모델 {env['LLM_MODEL']}, 최대 호출 수 합계 {sum(CAPS.values())}번")

    from server.publisher import Publisher
    from server.service import Registry, cfg_from_env
    import meeting_summary            # 팀 코드는 summary/ 를 경로에 넣고 이 이름으로 부른다 (summary.meeting_summary 는 다른 사본)

    usage = {"calls": 0, "input_tokens": 0, "output_tokens": 0}

    def count_usage(provider, model, task, tin, tout):      # 팀 코드의 토큰 연결점 (server/main.py 와 같은 자리)
        usage["calls"] += 1
        usage["input_tokens"] += tin
        usage["output_tokens"] += tout
    meeting_summary.USAGE_HOOK = count_usage

    out = Path(a.out) / a.meeting
    out.mkdir(parents=True, exist_ok=True)
    got = []

    def capture(url, payload):
        got.append({"url": url.rsplit("/", 1)[-1], "recvAt": time.time(), "payload": payload})
        return True, False, 200

    pub = Publisher("http://replay.local", sender=capture, board_interval=0)
    reg = Registry(cfg_from_env(env), publisher=pub, env=env)
    lines = load_lines(a.meeting, not a.no_backchannel)
    ag = json.load(open(SYN / "agendas" / f"{a.meeting}.agendas.json", encoding="utf-8"))
    if a.provider != "echo" and ag.get("status", "confirmed") != "confirmed":     # 평가 입력은 사용자가 확정한 안건만
        sys.exit(f"{a.meeting} 안건이 아직 확정되지 않음 (status={ag['status']})")

    assert reg.receive_event(str(mid), {"meetingId": mid, "event": "start", "atMs": 0, "wall": "2026-10-02T19:00:00.000+09:00"})["accepted"]
    r = reg.receive_agendas(str(mid), {"meetingId": mid, "version": 1, "attendees": ag["attendees"], "agendas": ag["agendas"]})
    assert r["accepted"], r
    for b in batches(mid, lines):
        reg.receive_batch(str(mid), b)
        reg.wait_idle(str(mid), 300)
        pub.wait_idle(30)
    end_ms = lines[-1]["endMs"] + 1000
    reg.receive_event(str(mid), {"meetingId": mid, "event": "end", "atMs": end_ms, "wall": "2026-10-02T19:30:00.000+09:00"})
    reg.wait_idle(str(mid), 600)
    pub.wait_idle(60)

    with open(out / "boards.jsonl", "w", encoding="utf-8") as f:
        for g in got:
            f.write(json.dumps(g, ensure_ascii=False) + "\n")
    boards = [g["payload"] for g in got if g["url"] == "agenda-board"]
    if boards:
        json.dump(max(boards, key=lambda b: b.get("version", 0)), open(out / "final_board.json", "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
    st = reg.status(str(mid))
    st["usage"] = dict(usage, costUSD=round(usage["input_tokens"] * 0.10 / 1e6 + usage["output_tokens"] * 0.50 / 1e6, 5))
    json.dump(st, open(out / "status.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=str)
    kinds = {}
    for g in got:
        kinds[g["url"]] = kinds.get(g["url"], 0) + 1
    print(f"줄 {len(lines)}개, 묶음 {len(batches(mid, lines))}개 재생. 받은 PUT: {kinds}")
    print(f"저장: {out}")
    for k in ("usage", "llmCalls", "errors", "agendaClassification", "agendaSummary", "agendaStatus", "agendaOpinions", "agendaTodos", "agendaOffTopic"):
        print(" ", k, json.dumps(st.get(k), ensure_ascii=False, default=str)[:300])


if __name__ == "__main__":
    main()
