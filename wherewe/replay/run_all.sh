#!/usr/bin/env bash
# 나머지 회의를 3개씩 동시에 재생한다. 사용: set -a; . ./.env; set +a; bash wherewe/replay/run_all.sh
set -u
mkdir -p out/replay/logs
printf "%s\n" A2 A3 A4 A5 A6 B1 B2 B3 B4 | xargs -P 3 -I{} sh -c 'python wherewe/replay/replay_meeting.py {} --provider openai > out/replay/logs/{}.log 2>&1; echo "{} 끝 (종료코드 $?)"'
