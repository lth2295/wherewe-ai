"""팀 서버 종료 처리가 끝났나 (team_api.team_settled). 실행: python wherewe/tests/test_settled.py
S5(12-09): 팀 /status 의 queued(qsize)는 처리 중인 일감을 세지 않아, 종료 처리가 도는 동안 0 이었고 화면이 마지막 보드 전에 초안을 만들었다."""
import pathlib, queue, sys, threading
ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from wherewe.team_api import team_settled


class M:
    def __init__(self):
        self.queue, self.terms_queue, self.ended_at = queue.Queue(), queue.Queue(), None


class Reg:
    def __init__(self, **ms): self.meetings = ms


class Pub:
    def __init__(self): self.cond, self.pending, self.busy = threading.Condition(), {}, False


m, pub = M(), Pub()
reg = Reg(**{"7": m})
assert team_settled(reg, pub, 99), "팀 서버가 모르는 회의는 기다릴 것이 없다"
assert not team_settled(reg, pub, 7), "종료 처리를 아직 안 마침"

# 종료 일감을 꺼내 처리하는 중: qsize 는 0 이지만 끝나지 않았다 (예전 판정은 여기서 끝났다고 봤다)
m.queue.put(("end", {})); m.queue.get()
assert m.queue.qsize() == 0 and not team_settled(reg, pub, 7)
m.queue.task_done(); m.ended_at = 1.0
pub.pending[("7", "agenda_board")] = {}
assert not team_settled(reg, pub, 7), "마지막 보드를 아직 안 보냄"
pub.pending.clear(); pub.busy = True
assert not team_settled(reg, pub, 7), "보내는 중"
pub.busy = False
assert team_settled(reg, pub, 7) and team_settled(reg, pub, "7")
pub.pending[("8", "agenda_board")] = {}
assert team_settled(reg, pub, 7), "다른 회의의 보낼 것은 상관없다"
m.terms_queue.put(("end", {}))
assert not team_settled(reg, pub, 7), "용어 대기열에 남은 일감"
m.terms_queue.get(); m.terms_queue.task_done()
assert team_settled(reg, None, 7)
print("종료 처리 끝남 시험 통과 (처리 중 일감, 보낼 것·보내는 중, 다른 회의, 모르는 회의)")
