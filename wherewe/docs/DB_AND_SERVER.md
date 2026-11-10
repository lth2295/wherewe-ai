# DB와 서버 (WhereWe)

팀 AI 서버(`server/`)를 **고치지 않고** 그대로 불러와서, 그 위에 WhereWe 라우터와 DB 표를 얹은 구조예요.
Java 백엔드가 없어도 끝까지 돌도록, 팀 서버가 "백엔드로 보내던 결과"를 이 서버가 받아서 DB에 쌓아요.

## 흐름
```
회의 줄·알림 ──▶ 팀 server/ (요약·분류·상태·의견·할 일·미결, 메모리에서 처리)
                    │  PUT live-summary / agenda-classification / agenda-board  (BACKEND_BASE_URL = 이 서버)
                    ▼
              wherewe/api (결과 받기) ──▶ DB: wherewe_boards
화면 ◀── wherewe/api (회의·발언·보드 읽기, ① 돌리기·알림, ② 돌리기·확인 목록, 질문하기, 실행 기록)
```

## 실행 (저장소 맨 위 폴더, Mac 터미널)
처음 한 번만 하는 것과 매번 하는 것이 섞여 있어서 순서대로 적어요.

1. 설정 파일 만들기 (처음 한 번): `cp .env.example .env` 후 `RAG_APP_PASSWORD`, `POSTGRES_PASSWORD`를 채워요.
2. 환경변수 불러오기 (터미널을 새로 열 때마다): `set -a; . ./.env; set +a`
3. DB 띄우기: `docker compose -f rag/docker-compose.yml --env-file .env up -d`
   - 팀 compose 파일을 루트 `.env` 하나로 쓰는 방법이에요. 이미 `rag/` 쪽으로 띄워 둔 DB가 있으면 같은 DB가 그대로 이어져요.
   - 이 파일은 `rag`와 `rag_test` 두 DB를 만들어요. WhereWe 표도 `rag` DB 안에 `wherewe_` 접두어로 들어가요.
4. 표 만들기 (처음 한 번, 표가 바뀌면 다시): `python -m wherewe.db.migrate`
   - 팀 표가 아직 없으면 `python -m rag.migrate`도 한 번 해요.
5. 서버 켜기: `uvicorn wherewe.api.app:app --port 8000`
   - 주소 확인: <http://127.0.0.1:8000/docs>
   - `.env`에 `RAG_DATABASE_URL`이 있으면 팀의 RAG도 같이 켜져요 (임베딩 모델을 불러오느라 시작이 느려요).
6. 합성 회의를 흘려보내 보기: `python wherewe/replay/replay_to_server.py A1`
   - 서버의 `LLM_PROVIDER`가 `echo`(기본)면 모델을 안 불러서 비용이 0이에요. 실제 모델로 돌리려면 `.env`에서 `LLM_PROVIDER=openai`와 `LLM_MODEL`을 정한 뒤, 호출 수를 먼저 확인하고 돌려요.

## 표 (`wherewe_` 접두어)
| 표 | 내용 |
|---|---|
| `wherewe_meetings` | 회의. `workspace_id`는 1 고정, 계정 표는 없음 |
| `wherewe_utterances` | 발언 줄. `seq`가 근거 줄 번호와 같음 |
| `wherewe_boards` | 팀 서버가 보낸 가장 최신 결과 (요약, 분류, 안건 보드). 회의·종류마다 1줄 |
| `wherewe_agent_runs` / `wherewe_tool_calls` | ①② 질문 답변의 실행 기록과 도구 호출 (입력, 결과, 호출 수, 멈춘 이유) |
| `wherewe_alerts` / `wherewe_rechecks` | ①이 낸 알림, 보류한 건 |
| `wherewe_review_items` | ②의 확인 목록 (실행할 때마다 덮어씀) |
| `wherewe_answers` | 세 칸 답변 (회의 / 지난 회의록 / 일반 설명) |

확정 회의록 검색은 팀의 `rag_documents`·`rag_chunks`를 그대로 써요. `wherewe_meetings.minutes_doc_id`가 그 문서 번호를 가리킬 자리이고, 아직 채우는 코드는 없어요.

## API
- 팀 서버가 PUT하는 곳: `PUT /internal/meetings/{id}/live-summary | agenda-classification | agenda-board`
  - `version`이 정수가 아니면 400, 모르는 회의면 404. 요약·보드는 version이 같거나 큰 것만 덮어쓰고, 분류는 줄 번호별로 합쳐요 (팀 publisher와 같은 규칙).
- 화면용 (`/docs`에서 전체 확인): 회의 만들기·목록·상세, 발언 저장, 보드 읽기, ① `assistant/run`·`alerts`, ② `review/run`·`review-items`, `POST /wherewe/ask`, `answers/{id}`, `runs/{id}`
- 오류 형식은 팀 서버와 같아요: `{"error": "INVALID_INPUT" | "NOT_FOUND" | "NOT_READY" | "NO_UTTERANCES", "detail": "..."}`

## AI 자리 (지금은 가짜)
①②와 질문 답변은 `wherewe/api/slots.py`의 `FakeAI`가 답해요. 답에 `[시험용]`이 붙고, 모델은 부르지 않아요 (`model = "fake"`, `stop_reason = "fake"`).
가짜도 진짜와 같은 표에 같은 모양으로 쓰기 때문에, 진짜(`agents/agent1.py`, `agent2.py`, `answer3.py`)는 같은 이름의 메서드(`assistant`, `review`, `ask`)를 가진 클래스를 만들어 `make_router(pool, ai=...)`에 넘기면 바뀌어요. 아직 연결하지 않았어요.

## 시험
- 표·API 시험 (실제 Postgres 필요, LLM 안 씀): `python wherewe/tests/test_api_db.py`
  - 시험 DB 주소는 `WHEREWE_TEST_DATABASE_URL` (없으면 `RAG_TEST_DATABASE_URL`). DB 이름이 `test`로 끝나지 않으면 개발 DB를 지울까 봐 멈춰요.
- 확인한 환경: PostgreSQL 16 (pgvector 없이). 이 표들은 vector를 쓰지 않아요. Docker의 pg17 + pgvector에서 `python -m wherewe.db.migrate`가 되는지는 아직 못 해 봤어요.

## 알아둘 것
- 팀 서버는 회의 상태를 메모리에 들고 있어서, 서버를 재시작하면 진행 중인 회의 처리는 이어지지 않아요 (DB에 쌓인 결과는 남아요).
- 서버 간 인증(`verify_internal_request`)은 팀 코드 그대로 비어 있어요 (아무나 호출할 수 있음). 개발용으로만 쓰는 이유예요.
- 팀 서버는 화자를 구분하지 않아서, `wherewe_utterances.speaker`는 지금 채우지 않아요.
- 루트 `Dockerfile`은 아직 `wherewe/`를 이미지에 복사하지 않아요. 지금은 이 서버를 컴퓨터에서 직접 띄우는 용도이고, 배포 단계에서 `COPY wherewe/`를 추가해야 해요.
