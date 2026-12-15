# WhereWe 화면

`WhereWe 화면 설계 v2` 의 37개 화면을 React + TypeScript + Vite 로 옮기고, 화면 기획서 v4 의 AI 화면(AI가 한 일 보기, 확인 목록 처리, 더 물어보기의 세 상태, 회의 중 카드)을 더한 것. WhereWe 서버(`wherewe/api`)가 켜져 있으면 새로 만든 회의는 **서버로 진행**하고, 꺼져 있으면 예전처럼 **가짜 데이터**로 돈다.

## 실행

```bash
cd frontend
npm install
npm run dev   # http://localhost:5173
```

아무 이메일·비밀번호로 로그인된다. 왼쪽 아래 **데모** 버튼으로 진행자 / 참석자를 바꾸고, 공용 보드를 새 탭으로 연다.

- 역할은 탭마다 따로다. 진행자 탭, 참석자 탭, 공용 보드 탭을 같이 띄우면 진행자가 시작·종료할 때 나머지가 따라 넘어간다.
- 회의 준비의 **진행 방식**에서 둘 중 하나를 고른다 (기본은 실제 회의).
  - **실제 회의**: 진행자가 회의 화면 아래 입력 칸에 발언을 적어 넣는다 (Enter 또는 "넣기"). 넣은 줄은 지금 안건에 붙고, 회의 시작부터 잰 시각이 같이 남는다.
    "마이크로 받기"를 누르면 브라우저 음성 인식(Chrome·Edge, `src/data/speech.ts`)으로 끝난 문장마다 한 줄씩 넣는다.
    소리가 브라우저 회사(Chrome 은 Google) 서버로 가기 때문에 처음 켤 때 알리고 동의를 받는다 (동의는 그 브라우저에 기억).
  - **데모 대본**: 가짜 대본(`src/data/script.ts`)이 2.5초에 한 줄씩 나오고, 줄에 붙은 결정·알림·요약이 같이 뜬다.

## 정적 시연판 (GitHub Pages)

`main` 에 화면이 바뀌어 올라가면 `.github/workflows/pages.yml` 이 https://lth2295.github.io/wherewe-ai/ 로 올린다. 서버·모델 없이 돈다.

- `VITE_STATIC_DEMO=1` 로 빌드하면 화면은 서버 대신 `public/demo-api/` 의 응답 파일을 읽는다 (`src/data/api.ts` 의 `staticPath`). 쓰기(POST·PUT)는 하지 않는다.
- 응답 파일은 진짜 모델로 돌린 E2E 10차의 회의 두 개를 개발 DB 에서 읽기만 해서 뽑은 것이다: `python -m wherewe.eval.export_demo_api` (0원). 이 회의는 읽기 전용으로 목록에 들어오고, 새로 만든 회의는 가짜 데이터로 돈다.
- 로그인 화면 대신 안내와 [바로 둘러보기]만 보인다 (계정이 없다). 진행 방식 기본값은 데모 대본이다.
- 하위 경로(`/wherewe-ai/`)에서 돌도록 `BASE_PATH` 를 주고, 주소를 바로 열어도 뜨게 `404.html` 을 `index.html` 과 같게 둔다.

```bash
BASE_PATH=/wherewe-ai/ VITE_STATIC_DEMO=1 npm run build
```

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
| 회의 준비 "지난 회의에서 안 끝난 일" | 모임 이름을 쓰면 `GET /wherewe/previous-todos?series=` (0.4초 기다렸다 읽음). [끝남]/[이어서] 고른 것은 회의 만들 때 `carryOver` 로 같이 보낸다 |
| 회의 시작 | `POST /wherewe/meetings` (회의 만들기, 진행자·안건·`carryOver` 포함) → 팀 서버에 시작 알림·안건 목록 |
| 발언 한 줄 (입력·음성·대본) | `POST .../utterances` (발언 저장) + 팀 서버 줄 묶음 (한 줄 = 묶음 하나, 실제 회의는 시작부터 잰 시각을 같이 보냄) |
| 결정·할 일·요약·지금 안건 | 안건 보드 `GET .../board` 를 2.5초마다 읽어 바꾼다 |
| 먼저 알려드려요 | ① 알림 `GET .../alerts`. 카드마다 근거 발언(`evidenceSeqs`)을 펼쳐 보고, 지난 결정과 달라 보이면 지난 회의록 줄(`pastRef`)을 보인다. "챙길 것"(담당·기한 없음)은 진행자 탭에만 보인다. [도움 안 됨]은 `POST .../alerts/{alertId}/not-helpful` 로 누른 사실만 남기고, AI가 한 일 보기에 "도움 안 됨이 눌린 알림 k개 / 알림 n개"로 보인다 |
| 회의 마무리 | 팀 서버에 종료 알림 → 팀 서버가 종료 처리와 마지막 보드 전송을 끝낼 때까지(`GET /wherewe/meetings/{id}/settled`) 기다린 뒤 초안을 만든다 (최대 150초). 보드가 결정됨으로 본 안건은 완료 표시가 없어도 미완료 안건에 넣지 않는다 |
| 회의록 작성 위 "확인이 필요해요" | ② 확인 목록 `GET .../review-items`. 정리 중에 읽고, 회의록 작성을 열 때와 ② 가 도는 동안(`GET .../runs`) 4초마다 다시 읽는다 (최대 3분). 종류별 버튼으로 확인하면 `PUT .../review-items/{itemId}` (`checked`, `resolution`) |
| AI가 한 일 보기 (회의록 작성·열람의 버튼, `/meetings/:id/ai-log`) | 회의별 실행 목록 `GET .../runs` → 마지막 ② 실행의 도구 호출 `GET /wherewe/runs/{id}`, ① 판단 기록 `GET .../assistant-decisions`. 열 때와 "다시 읽기"를 누를 때만 읽는다 |
| 더 물어보기 | `POST /wherewe/ask` → `GET /wherewe/answers/{id}`. 서버는 답을 다 만든 뒤 응답하므로, 기다리는 동안 0.7초마다 이 회의의 새 답변 실행(`GET .../runs` → `GET /wherewe/runs/{id}`)을 읽어 "발언에서 찾기 · N줄 → 지난 회의록 찾기(앞 회의록이 없으면 건너뜀) → 세 칸으로 정리"를 보인다. 실패면 [다시 시도], 어디에도 없으면 두 칸과 안건 제목으로 만든 다시 물어볼 질문 2개 |
| 회의록 초안·고치기·확정 | `PUT .../minutes` (고친 뒤 0.8초 기다렸다 올림, 확정은 바로). 화면 위에 "서버에 저장됨 / 저장하는 중 / 오류"가 보인다 |
| 확정한 회의록 열람 위 "다음 회의에서 찾아볼 수 있어요" | 서버가 확정 회의록을 팀 RAG 에 넣은 상태 (`GET .../minutes` 의 `ragStatus`, 넣는 중이면 5초마다). 넣지 못했으면 "다시 넣기" → `POST .../minutes/rag` |
| 홈 목록 | `GET /wherewe/meetings` 를 30초마다·창으로 돌아올 때 읽어, 회의록이 있는 서버 회의를 받아 온다 (`GET .../minutes`, `.../utterances`, `.../review-items`) |

- 서버와 주고받는 일은 회의를 진행하는 탭 하나만 한다. 어디까지 보냈는지는 회의 안(`server`)에 적어 두어 탭이 바뀌어도 이어진다.
- 서버의 ①②·질문은 기본이 시험용 가짜(`[시험용]`)다. 진짜로 돌리려면 서버를 `WHEREWE_ASK=real`, `WHEREWE_REVIEW=real`, `WHEREWE_ASSISTANT=real` 로 켠다 (모델 비용이 든다). 가짜 서버에서는 ①②가 저절로 돌지 않으니 `POST .../assistant/run`, `POST .../review/run` 을 직접 부른다. 더 물어보기의 세 상태는 질문에 `[시험:느림]`(단계마다 1.5초), `[시험:실패]`, `[시험:없음]`을 넣어 띄운다.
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
| A8~A10 회의록 작성·전체 발언·확정 | `pages/MinutesEdit.tsx`, `components/MinutesDoc.tsx`, `components/Transcript.tsx`, `components/ReviewList.tsx` (확인 목록) |
| A12·B8 회의록 열람 | `pages/MinutesView.tsx` |
| C2~C5 공용 보드 | `pages/Board.tsx` |
| D3~D7 회의록 양식 | `pages/Templates.tsx` |
| E1 AI가 한 일 보기 (시연·평가용) | `pages/AgentLog.tsx`, `data/agentlog.ts` (기록 → 문장) |

## 아직 가짜인 것

최신 화면 기획서는 v4 다. v4 와 화면마다 대조한 표(S1~S4 뒤 상태 포함)와 범위 밖으로 둔 것은 `wherewe/docs/ROADMAP.md` 에 있다.

- [도움 안 됨]은 누른 기록만 남긴다. 같은 종류 알림을 끄거나 ① 의 판단에 쓰지 않는다. 누른 사람은 브라우저마다 만든 이름(`wherewe-viewer`)으로 세서, 같은 사람이 다른 브라우저에서 누르면 두 번 센다.

- 로그인, 양식, 질문 기록은 서버에 API 가 없어 `src/data/store.ts` 가 브라우저 localStorage 에 둔다.
- 다른 브라우저에서 받아 오는 회의는 **회의록이 있는 것만**이다. 회의록 전인 서버 회의(예: `replay_to_server.py` 로 흘린 회의)는 목록에 안 나온다.
- 받아 온 회의에는 회의 중 상태(결정·할 일 보드, 안건 완료 표시, 알림)가 없다. 그래서 회의록 위 안건 완료 칸은 숨기고, 발언 시각은 회의 시작부터 잰 시간(`02:30`)으로 보인다. 발언의 안건 나눔도 받아 오지 않는다.
- 실제 회의의 발언은 진행자가 적거나 브라우저 음성 인식으로 받은 글이다. 녹음 파일은 남기지 않고, **누가 말했는지 나누지 않는다** (모두 한 줄씩 같은 화자).
  음성 인식은 브라우저가 제공하는 것이라 Chrome·Edge 에서만 되고, 정확도는 브라우저에 달려 있다. 참석자 탭은 발언을 넣지 못한다.
- 서버 없이 진행한 실제 회의는 입력한 발언만 남고 결정·요약·알림은 나오지 않는다 (가짜 데이터는 대본에만 붙어 있다).
- 화면에서 고친 것(결정 취소, 지금 안건 바꾸기, 완료 표시)은 서버로 보내지 않는다. 팀 서버에 받는 API 는 있다 (`decision-edits`, `status-edits` 등).
- 화면의 안건에는 "결정할 사항"이 따로 없어서 안건 제목을 결정할 사항 하나로 보낸다.
- 양식 PDF는 읽지 않는다. 파일 이름이 `.pdf` 면 섹션 4개를 가짜로 내고, 아니면 읽기 실패 화면을 보여 준다.
