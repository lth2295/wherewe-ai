# WhereWe 화면

`WhereWe 화면 설계 v2` 의 37개 화면을 React + TypeScript + Vite 로 옮긴 것. WhereWe 서버(`wherewe/api`)가 켜져 있으면 새로 만든 회의는 **서버로 진행**하고, 꺼져 있으면 예전처럼 **가짜 데이터**로 돈다.

## 실행

```bash
cd frontend
npm install
npm run dev   # http://localhost:5173
```

아무 이메일·비밀번호로 로그인된다. 왼쪽 아래 **데모** 버튼으로 진행자 / 참석자를 바꾸고, 공용 보드를 새 탭으로 연다.

- 역할은 탭마다 따로다. 진행자 탭, 참석자 탭, 공용 보드 탭을 같이 띄우면 진행자가 시작·종료할 때 나머지가 따라 넘어간다.
- 회의를 시작하면 가짜 대본(`src/data/script.ts`)이 2.5초에 한 줄씩 나오고, 줄에 붙은 결정·알림·요약이 같이 뜬다.

## 서버에 붙여 쓰기

개발 서버는 `/wherewe`, `/internal` 요청을 WhereWe 서버로 넘긴다 (`vite.config.ts`, 기본 `http://127.0.0.1:8000`, 바꾸려면 `WHEREWE_API`).
서버 띄우는 법은 `wherewe/docs/DB_AND_SERVER.md`. 팀 서버가 만든 보드가 이 서버로 오도록 `BACKEND_BASE_URL` 을 서버 자신의 주소로 둔다. 확정한 회의록을 팀 RAG 에 넣은 결과도 이 주소로 받는다.

```bash
# 저장소 맨 위에서 (모델을 안 부르는 echo, 비용 0)
LLM_PROVIDER=echo BACKEND_BASE_URL=http://127.0.0.1:8000 uvicorn wherewe.api.app:app --port 8000
# 다른 터미널에서
cd frontend && npm run dev
```

왼쪽 아래 버튼이 **서버 · 진행자** 로 바뀌면 붙은 것이다. 이때 새로 만든 회의는 이렇게 돈다.

| 화면에서 | 서버로 |
|---|---|
| 회의 시작 | `POST /wherewe/meetings` (회의 만들기, 진행자·안건 포함) → 팀 서버에 시작 알림·안건 목록 |
| 대본 한 줄 | `POST .../utterances` (발언 저장) + 팀 서버 줄 묶음 (한 줄 = 묶음 하나) |
| 결정·할 일·요약·지금 안건 | 안건 보드 `GET .../board` 를 2.5초마다 읽어 바꾼다 |
| 먼저 알려드려요 | ① 알림 `GET .../alerts` |
| 회의 마무리 | 팀 서버에 종료 알림 → 팀 대기열이 빌 때까지 기다린 뒤 초안을 만든다 (최대 90초) |
| 회의록 작성 위 "확인해 볼 곳" | ② 확인 목록 `GET .../review-items` (종료 뒤 3분 동안 읽는다) |
| 더 물어보기 | `POST /wherewe/ask` → `GET /wherewe/answers/{id}` |
| 회의록 초안·고치기·확정 | `PUT .../minutes` (고친 뒤 0.8초 기다렸다 올림, 확정은 바로). 화면 위에 "서버에 저장됨 / 저장하는 중 / 오류"가 보인다 |
| 확정한 회의록 열람 위 "다음 회의에서 찾아볼 수 있어요" | 서버가 확정 회의록을 팀 RAG 에 넣은 상태 (`GET .../minutes` 의 `ragStatus`, 넣는 중이면 5초마다). 넣지 못했으면 "다시 넣기" → `POST .../minutes/rag` |
| 홈 목록 | `GET /wherewe/meetings` 를 30초마다·창으로 돌아올 때 읽어, 회의록이 있는 서버 회의를 받아 온다 (`GET .../minutes`, `.../utterances`, `.../review-items`) |

- 서버와 주고받는 일은 대본을 트는 탭 하나만 한다. 어디까지 보냈는지는 회의 안(`server`)에 적어 두어 탭이 바뀌어도 이어진다.
- 서버의 ①②·질문은 기본이 시험용 가짜(`[시험용]`)다. 진짜로 돌리려면 서버를 `WHEREWE_ASK=real`, `WHEREWE_REVIEW=real`, `WHEREWE_ASSISTANT=real` 로 켠다 (모델 비용이 든다). 가짜 서버에서는 ①②가 저절로 돌지 않으니 `POST .../assistant/run`, `POST .../review/run` 을 직접 부른다.
- 서버 없이 만든 회의(처음 들어 있는 예시 회의 포함)는 서버가 켜져도 가짜로 돈다.
- 서버 회의의 회의록은 **서버가 원본**이고 localStorage 는 사본이다. 올리지 못한 고침은 표시(`minutesDirty`)를 남겨 두었다가 다시 올린다.
  저장할 때 마지막으로 읽은 `version` 을 같이 보내서, 그사이 다른 브라우저가 고쳤으면 서버가 거절한다(409). 그때는 서버 쪽 회의록으로 바꾸고
  "방금 고친 내용은 저장되지 않았다"고 알린다 (합치지는 않는다). 확정한 회의록은 서버도 고치지 않는다.

## 화면과 파일

| 설계 | 파일 |
|---|---|
| A1·A2 로그인·가입 | `pages/Auth.tsx` |
| A3·A11·B2·B7 홈 | `pages/Home.tsx` |
| A4 회의 준비 | `pages/Prepare.tsx` |
| A5·A6 진행자 회의·마무리 확인 | `pages/HostRoom.tsx` |
| B3~B6 참석자 대기·회의·더 물어보기·종료 | `pages/GuestRoom.tsx` |
| A7 초안 만드는 중 | `pages/Drafting.tsx` |
| A8~A10 회의록 작성·전체 발언·확정 | `pages/MinutesEdit.tsx`, `components/MinutesDoc.tsx`, `components/Transcript.tsx` |
| A12·B8 회의록 열람 | `pages/MinutesView.tsx` |
| C2~C5 공용 보드 | `pages/Board.tsx` |
| D3~D7 회의록 양식 | `pages/Templates.tsx` |

## 아직 가짜인 것

- 로그인, 양식, 질문 기록은 서버에 API 가 없어 `src/data/store.ts` 가 브라우저 localStorage 에 둔다.
- 다른 브라우저에서 받아 오는 회의는 **회의록이 있는 것만**이다. 회의록 전인 서버 회의(예: `replay_to_server.py` 로 흘린 회의)는 목록에 안 나온다.
- 받아 온 회의에는 회의 중 상태(결정·할 일 보드, 안건 완료 표시, 알림)가 없다. 그래서 회의록 위 안건 완료 칸은 숨기고, 발언 시각은 회의 시작부터 잰 시간(`02:30`)으로 보인다. 발언의 안건 나눔도 받아 오지 않는다.
- 발언은 녹음·STT 대신 가짜 대본을 서버에 보낸다. 서버로 진행해도 대본 글은 같다.
- 화면에서 고친 것(결정 취소, 지금 안건 바꾸기, 완료 표시)은 서버로 보내지 않는다. 팀 서버에 받는 API 는 있다 (`decision-edits`, `status-edits` 등).
- 화면의 안건에는 "결정할 사항"이 따로 없어서 안건 제목을 결정할 사항 하나로 보낸다.
- 마이크 확인은 진짜 마이크를 쓰지만, 녹음·STT 는 하지 않는다.
- 양식 PDF는 읽지 않는다. 파일 이름이 `.pdf` 면 섹션 4개를 가짜로 내고, 아니면 읽기 실패 화면을 보여 준다.
