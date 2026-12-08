# ② 서버 방식 평가 입력 (wherewe/docs/REVIEW_SERVER_EVAL.md)
- boards/<회의>.json: 예전 평가 때 팀 서버로 재생해 둔 마지막 안건 보드 (out/replay/<회의>/final_board.json 복사)
- a1/<회의>.json: 예전 평가에서 진짜 모델로 돌린 ① 고정 방식 결과의 알림·보류 (source 에 원래 파일)
새 모델 호출 없이 복사만 했어요.
- 2차 최종(C1~E4, 12-08): 이 폴더에 같은 모양으로 더함. 확정 안건으로 팀 서버를 진짜 모델로 재생한 마지막 보드(`boards/<회의>.json`, 호출·토큰은 `boards/<회의>.status.json`)와,
  그 보드 순서로 ① 고정 방식을 한 번 돌린 알림·보류(`a1/<회의>.json`, `usage` 에 토큰). 기준은 `wherewe/docs/REVIEW_SERVER_EVAL_2.md`.
