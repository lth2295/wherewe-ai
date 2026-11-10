#!/usr/bin/env bash
# 개발용 3개 회의(A2, A3, B1)를 두 방식으로 N번 반복한다. 사용: bash wherewe/agents/run_dev.sh 3
# 호출 약 230번/회 (N=3이면 약 700번). 결과: out/agent1/<회의>/<방식>_past_scan_r<번호>.json
# 실패하면 이유가 out/agent1/logs/<회의>_<방식>_r<번호>.log 에 남는다.
set -u
N=${1:-3}
mkdir -p out/agent1/logs
for r in $(seq 1 "$N"); do
  for m in A2 A3 B1; do
    for mode in agent fixed; do
      log="out/agent1/logs/${m}_${mode}_r${r}.log"
      if python -m wherewe.agents.run_agent1 "$m" --mode "$mode" --provider openai --past --scan --tag "r$r" --max-calls 200 > "$log" 2>&1; then
        echo "반복 $r $m $mode 끝"
      else
        echo "반복 $r $m $mode 실패 → $(tail -1 "$log" | cut -c1-120)"
      fi
    done
  done
done
