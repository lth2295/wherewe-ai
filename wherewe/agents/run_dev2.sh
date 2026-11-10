#!/usr/bin/env bash
# ② 마무리를 개발용 3개 회의(A2, A3, B1)에서 ①의 두 방식 결과와 함께 돌린다. 먼저 run_dev.sh 가 끝나 있어야 한다.
# 사용: bash wherewe/agents/run_dev2.sh   (모델 호출 회의당 2번, 약 12번)
set -u
for m in A2 A3 B1; do
  for mode in agent fixed; do
    f="out/agent1/$m/${mode}_past_scan_r1.json"
    if [ ! -f "$f" ]; then echo "$m $mode: ① 결과가 없음($f)"; continue; fi
    python -m wherewe.agents.run_agent2 "$m" --provider openai --past --a1 "$f" --tag "$mode" 2>&1 | grep -v "Loading weights"
  done
done
