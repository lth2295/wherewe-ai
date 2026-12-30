# DB와 서버 (WhereWe)

팀 AI 서버(`server/`)를 **고치지 않고** 그대로 불러와서, 그 위에 WhereWe 라우터와 DB 표를 얹은 구조예요.
Java 백엔드가 없어도 끝까지 돌도록, 팀 서버가 "백엔드로 보내던 결과"를 이 서버가 받아서 DB에 쌓아요.

## 흐름
```
회의 줄·알림 ──▶ 팀 server/ (요약·분류·상태·의견·할 일·미결, 메모리에서 처리)
                    │  PUT live-summary / agenda-classification / agenda-board  (BACKEND_BASE_URL = 이 서버)
                    ▼
              wherewe/api (결과 받기) ──▶ DB: wherewe_boards
화면 ◀── wherewe/api (회의·발언·보드 읽기, 회의록 읽기·저장, ① 돌리기·알림, ② 돌리기·확인 목록, 질문하기, 실행 기록)
```

## 실행 (저장소 맨 위 폴더, Mac 터미널)
처음 한 번만 하는 것과 매번 하는 것이 섞여 있어서 순서대로 적어요.

1. 설정 파일 만들기 (처음 한 번): `cp .env.example .env` 후 `RAG_APP_PASSWORD`, `POSTGRES_PASSWORD`를 채워요.
2. 환경변수 불러오기 (터미널을 새로 열 때마다): `set -a; . ./.env; set +a`
3. DB 띄우기: `docker compose -f rag/docker-compose.yml --env-file .env up -d`
   - 팀 compose 파일을 루트 `.env` 하나로 쓰는 방법이에요. 이미 `rag/` 쪽으로 띄워 둔 DB가 있으면 같은 DB가 그대로 이어져요.
   - 이 파일은 `rag`와 `rag_test` 두 DB를 만들어요. WhereWe 표도 `rag` DB 안에 `wherewe_` 접두어로 들어가요.
4. 표 만들기 (처음 한 번, 표가 바뀌면 다시): `python -m wherewe.db.migrate`
   - 빠진 것만 적용해요. 새 코드에 표·칸이 늘었는데 안 하면 API가 503 `NOT_READY`("마이그레이션 필요")를 돌려줘요.
   - 팀 표가 아직 없으면 `python -m rag.migrate`도 한 번 해요.
5. 서버 켜기: `uvicorn wherewe.api.app:app --port 8000`
   - 주소 확인: <http://127.0.0.1:8000/docs>
   - `.env`에 `RAG_DATABASE_URL`이 있으면 팀의 RAG도 같이 켜져요 (임베딩 모델을 불러오느라 시작이 느려요).
6. 합성 회의를 흘려보내 보기: `python wherewe/replay/replay_to_server.py A1`
   - 서버의 `LLM_PROVIDER`가 `echo`(기본)면 모델을 안 불러서 비용이 0이에요. 실제 모델로 돌리려면 `.env`에서 `LLM_PROVIDER=openai`와 `LLM_MODEL`을 정한 뒤, 호출 수를 먼저 확인하고 돌려요.

## 표 (`wherewe_` 접두어)
| 표 | 내용 |
|---|---|
| `wherewe_meetings` | 회의. `workspace_id`는 1 고정, 계정 표는 없음. 진행자(`host`)·안건 목록(`agendas`)도 둠 |
| `wherewe_minutes` | 회의록 본문 (회의마다 1줄). 화면의 절·줄 모양 그대로(`doc`), `draft`/`confirmed`, 저장할 때마다 오르는 `version`, 팀 RAG에 넣은 상태(`rag_status`: `sent`/`ready`/`failed`/`not_sent`, `rag_error`) |
| `wherewe_utterances` | 발언 줄. `seq`가 근거 줄 번호와 같음 |
| `wherewe_boards` | 팀 서버가 보낸 가장 최신 결과 (요약, 분류, 안건 보드). 회의·종류마다 1줄 |
| `wherewe_agent_runs` / `wherewe_tool_calls` | ①② 질문 답변의 실행 기록과 도구 호출 (입력, 결과, 호출 수, 멈춘 이유) |
| `wherewe_alerts` / `wherewe_rechecks` | ①이 낸 알림, 보류한 건 |
| `wherewe_assistant_decisions` | ①이 후보마다 내린 판단(알림·보류·안 함)과 이유. '안 함'은 여기에만 남아요. 화면 "AI가 한 일 보기"용이고 ②는 읽지 않아요 (0008). 판단마다 마지막 모델 답 원문(`raw`, 앞 4000자)도 남겨 이유가 빈 판단을 나중에 가려요. 화면에는 내지 않고 `assistant-decisions` API 로만 봐요 (0011) |
| `wherewe_alert_feedback` | 회의 중 ① 알림 카드에 [도움 안 됨]을 누른 기록. 누른 사실·역할(host/guest)·브라우저마다 만든 viewer 만 남기고 이유·글은 받지 않아요. 같은 viewer 는 한 번만 세요 (0010) |
| `wherewe_review_items` | ②의 확인 목록 (실행할 때마다 덮어씀) |
| `wherewe_answers` | 세 칸 답변 (회의 / 지난 회의록 / 일반 설명) |

확정 회의록 검색은 팀의 `rag_documents`·`rag_chunks`를 그대로 써요. `wherewe_meetings.minutes_doc_id`가 그 문서 번호를 가리켜요.

### 확정 회의록을 팀 RAG에 넣기 (`wherewe/api/minutes_rag.py`)
- 회의록을 확정하면(`PUT .../minutes`, `status: confirmed`) 이 서버가 백엔드 역할로 회의록을 팀 확정 회의록 형식(`formatVersion 1.0`)으로 바꿔 팀 RAG 접수 대기열에 넣어요 (`team_api.submit_minutes`, 팀 `POST /internal/rag/documents`와 같은 일).
- 팀 작업자가 조각을 나누고 임베딩한 뒤 `POST /internal/wherewe/rag-documents`로 결과를 알려 주면, 지금 확정본의 `version`과 같을 때만 `rag_status`를 적고 `ready`면 `minutes_doc_id`를 채워요. 그때부터 같은 모임의 다음 회의에서 질문하기·①·②가 이 회의록을 지난 회의록으로 찾아요.
- 바꾸는 규칙: 절 제목의 `1. ` 번호는 떼고, 줄은 `- 글`, 머리말이 있으면 `- 머리말: 글`, 할 일(제목에 "할 일"이 든 절의 줄, 다른 절의 할 일 표시 줄)은 `- 할 일 (담당 X, 기한 Y)`. 빈 절은 `해당 내용 없음`(팀 RAG가 넣지 않는 줄).
- 문서 번호는 **10억 + 회의 번호**예요. 같은 DB에 평가용 회의록(번호 101~990003)이 들어 있어서 겹치지 않게 떼었어요.
- 켜지는 조건: 서버에 `RAG_DATABASE_URL`이 있을 때(팀 RAG가 켜질 때와 같음). 결과를 받을 주소는 `BACKEND_BASE_URL`이라서, 이 값이 없으면 보내지 않고 `not_sent`와 이유를 남겨요. 접수가 실패해도 회의록 확정은 그대로 성공이에요.
- 다시 보내기: `POST /wherewe/meetings/{id}/minutes/rag` (못 보냈거나 실패했을 때, 이 기능 전에 확정한 회의록). 확정 전이면 409 `NOT_CONFIRMED`, RAG가 꺼져 있으면 503.
  - 팀에 같은 버전이 이미 있으면 팀은 작업도 콜백도 만들지 않아요. 그래서 팀 문서가 이미 `ready`면 바로 잇고, 처리 중이면 그 콜백을 기다려요.
- 화면: 회의록 열람 화면 위에 "다음 회의에서 AI가 이 회의록을 찾아볼 수 있어요 / 정리하는 중 / 넣지 못했어요 (다시 넣기)"가 보여요. 넣는 중이면 5초마다 다시 읽어요.
- 모델은 부르지 않아요 (임베딩은 팀의 로컬 모델).
- 한계: WhereWe 표만 비우고 회의 번호를 1부터 다시 쓰면 팀 RAG에 남은 같은 번호 문서와 섞이므로, 그때는 `rag_documents`에서 10억이 넘는 문서도 같이 지워야 해요 (같은 번호·같은 버전이면 옛 문서를 "이미 넣음"으로 보고 이어 버려요). `test_minutes_rag.py`는 시작할 때 지워요.

## API
- 팀 서버가 PUT하는 곳: `PUT /internal/meetings/{id}/live-summary | agenda-classification | agenda-board`
  - `version`이 정수가 아니면 400, 모르는 회의면 404. 요약·보드는 version이 같거나 큰 것만 덮어쓰고, 분류는 줄 번호별로 합쳐요 (팀 publisher와 같은 규칙).
- 화면용 (`/docs`에서 전체 확인): 회의 만들기·목록·상세, 발언 저장, 보드 읽기, ① `assistant/run`·`alerts`·`assistant-decisions`, ② `review/run`·`review-items`, `POST /wherewe/ask`, `answers/{id}`, 회의별 실행 목록 `meetings/{id}/runs`, `runs/{id}`, 회의 준비의 앞 회의 할 일 `GET /wherewe/previous-todos?series=`(회의 만들 때 `carryOver: {meetingId, done}` 로 [끝남] 고른 것을 보냄 → ② 는 그 할 일을 빼고 받음, 0009), 확인 목록 한 줄 확인 표시 `PUT .../review-items/{itemId}` (`checked`, `resolution`), ① 알림 [도움 안 됨] `POST .../alerts/{alertId}/not-helpful` (`role`, `viewer`; `GET .../alerts` 의 `notHelpful` 이 누른 사람 수, 0010), 팀 서버 종료 처리가 끝났나 `GET .../settled` (`{settled}`. 팀 `/status` 의 `queued` 는 처리 중인 일감을 세지 않아 화면은 이것을 보고 초안을 만든다)
- 발언 읽기: `GET /wherewe/meetings/{id}/utterances?after=0` (줄 번호 순 최대 2000줄, 더 있으면 `more: true`)
- 회의록: `GET /wherewe/meetings/{id}/minutes`, `PUT /wherewe/meetings/{id}/minutes` (본문 `{"doc", "status": "draft"|"confirmed", "templateName", "baseVersion"}`)
  - `baseVersion`은 마지막으로 읽거나 저장한 `version` (처음이면 `null`). 그사이 다른 곳에서 고쳤으면 409 `VERSION_CONFLICT`, 이미 확정이면 409 `MINUTES_CONFIRMED`. 둘 다 `current`에 서버 쪽 회의록을 같이 줘요.
  - 회의 목록(`GET /wherewe/meetings`)에 `minutes_status`, `minutes_version`이 붙어요.
  - 확정하면 팀 RAG에 넣고, 처리가 끝나면 `minutes-doc` 연결을 자동으로 채워요 (위 "확정 회의록을 팀 RAG에 넣기").
- 회의록 연결: `PUT /wherewe/meetings/{id}/minutes-doc` (본문 `{"docId": 숫자}`, 연결을 풀려면 `null`). 팀 RAG 문서(`rag_documents.doc_id`)와 회의를 이어 줘요. 문서를 RAG에 넣는 일 자체는 팀 `rag/`가 하고, 여기서는 번호만 이어요.
- 오류 형식은 팀 서버와 같아요: `{"error": "INVALID_INPUT" | "NOT_FOUND" | "NOT_READY" | "NO_UTTERANCES", "detail": "..."}`

## AI 자리
기본은 시험용 가짜예요. `wherewe/api/slots.py`의 `FakeAI`가 ①②와 질문 답변을 `[시험용]` 표시로 답하고 모델은 부르지 않아요 (`model = "fake"`, `stop_reason = "fake"`). 가짜 질문 답변은 질문 속 `[시험:느림]`·`[시험:실패]`·`[시험:없음]` 표시로 화면의 만드는 중·실패·없음 상태를 띄울 수 있어요. 질문 답변 실행 기록의 `get_utterances` 결과에는 읽은 줄 수(`count`)와 찾아볼 앞 회의록 수(`pastDocs`)가 남아, 화면이 답을 기다리는 동안 단계를 보여요.

**세 칸 답변·②·① 자동 동작은 진짜로 바꿀 수 있어요** (직접 돌리는 `POST .../assistant/run`은 아직 가짜):
- 켜기: 서버를 켜기 전에 `WHEREWE_ASK=real` (`.env`에 넣거나 `export`). 모델은 팀 설정 그대로 `RAG_LLM_PROVIDER`, `RAG_LLM_MODEL`, API 키를 써요.
- 코드: `wherewe/api/real_ai.py`의 `RealAI.ask`. 순서는 고정이에요: 발언·보드 읽기 → 지난 회의록 검색 → 모델 한 번 호출 → `answer3`가 칸마다 근거 검사 → 기록.
- 지난 회의록 검색 범위: 같은 작업공간·같은 모임(`series`)에서 이 회의보다 앞서고, 회의록 문서가 이어진(`minutes-doc`) 회의만. 모임(`series`)이 없으면 검색하지 않아요. 날짜가 둘 다 있고 다르면 날짜로, 같은 날이거나 날짜가 없으면 만든 순서로 앞뒤를 가려요.
- 기록: 답변은 `wherewe_answers`, 실행 한 번은 `wherewe_agent_runs`(모델 호출 수, 토큰), 읽기·검색은 `wherewe_tool_calls`. 검색 기록에는 문서 번호와 점수만 남기고 본문은 안 남겨요. 마지막 `check_answer` 줄에 프롬프트 판, 남긴 칸, 버린 이유, 모델 답 원문(4000자까지)을 남겨요 (12-09).
- 프롬프트: `agents/prompts/answer_3box_v2.md`(12-09부터). v1 과 달리 질문이 지난 회의를 물어도 이번 회의에서 같은 항목을 바꿨으면 회의 칸에 써요 (`ASK_CHANGED_DECISION.md`). 근거 검사는 글 안 [회N] 을 근거 번호로도 읽고, 다른 칸 표시([지N])로만 나온 번호는 빼고, 근거 표시만 있고 글이 없는 칸은 버려요. 글에 다른 칸 표시를 적었으면 그 글도 숫자·「」 검사 근거로 봐요 ("지난 회의의 3층과 달라 보여요 [회7][지1]", cites 는 그대로, 같은 문서 7절).
- 실패 처리: 모델 오류는 `status = failed`(답변과 실행 기록 모두 남음). 검색이 실패하면 회의 칸만으로 답하고 `notes`에 적어요. 근거 검사에서 칸이 버려진 것은 실패가 아니에요.
- 방식 고르기: `WHEREWE_ASK_MODE=fixed`(기본) 또는 `agent`. `agent`면 모델이 지난 회의록을 **자기가 고른 말로 최대 3번**까지 찾아 보고 답해요(`agents/answer_agent.py`). 회의 발언·보드는 고정 방식처럼 처음부터 모두 줘요. 칸 검사는 고정 방식과 같은 코드(`answer3.check_answer`)예요. 실행 기록 종류는 둘 다 `answer`이고, 에이전트는 `search_past_minutes` 도구 호출이 여러 줄 남고 모델 호출 수가 늘어요. 지난 회의록이 이어진 회의가 없으면 찾지 않고 모델을 한 번만 불러요. 어느 방식이 더 나은지는 아직 숫자가 없어요(아래 비교 참고).
- 지난 회의 검색 고르기: `WHEREWE_PAST_SEARCH=meeting`(기본, 회의 RAG v6, `wherewe/meeting_rag/serve.py`. 12-14 시리즈 F 답변 평가로 바꿈) 또는 `team`(팀 RAG 회의록 조각). 세 칸 답변에만 써요. ①②는 팀 RAG 그대로예요.
  - `meeting`이면 검색 직전에, 검색 범위의 회의 중 아직 색인하지 않았거나 바뀐 회의(회의록 버전·발언 수·만드는 법)만 색인해요. 회의록 글은 팀 `rag_chunks`를 칸별로 다시 모으고(팀 RAG에서 `ready`인 회의록만), 발언은 `wherewe_utterances`예요. 색인 기록은 `wherewe_rag_index_state`(마이그레이션 `0005`).
  - 색인에 LLM을 써요: 새로 색인하는 회의마다 회의 읽기 1번, 그 회의부터 뒤 회의마다 보고 잇기·바뀜 잇기 1번씩. 같은 입력은 서버가 떠 있는 동안 다시 부르지 않아요. 질문마다 질문 읽기 1번이 더 들어요. 이 호출·토큰도 실행 기록(`wherewe_agent_runs`)에 더하고, 검색 도구 기록에 `via`(meeting/team)·새로 색인한 회의 수·LLM 호출 수를 남겨요.
  - 색인·검색이 실패하면 팀 RAG로 찾아요(`via: team`, `fallbackFrom`). 질문 읽기만 실패하면 규칙으로 읽고 회의 RAG로 찾아요(`readError`).
  - 새 회의가 들어온 뒤 첫 질문은 색인 때문에 몇 초 더 걸려요. 회의록을 이을 때 미리 색인하는 것은 아직 없어요.
- 바꿔 끼우는 방법은 그대로예요: `make_router(pool, ai=...)`.

### ② 마무리 확인 (자동 실행)
- 켜기: `WHEREWE_REVIEW=real` (세 칸 답변과 따로 켜요. 둘 다 켜도 돼요). 켜면 회의가 끝날 때 자동으로 돌아요. 직접 돌리는 `POST /wherewe/meetings/{id}/review/run`도 같은 진짜 코드를 써요.
- 자동 실행 순서 (`wherewe/api/on_end.py`, 팀 `server/`는 안 고쳐요): 팀 서버가 `end` 알림을 새로 받아들이면 → 회의 상태를 `ended`로 바꾸고 → 팀 처리 대기열이 빌 때까지, 결과 전송이 끝날 때까지 기다린 뒤 → ②를 돌려요. 중복·무시된 알림, `end`가 아닌 알림, 숫자가 아닌 회의 번호에서는 안 돌아요. 기다리는 최대 시간은 `WHEREWE_END_WAIT_S`(기본 300초, 12-15 에 120초에서 늘림: 실제 회의 기록 50줄에서 팀 마무리가 141초 걸려 할 일 찾기·①·② 가 마지막 보드 전에 돌았어요. `GAP_TODOS.md` 끝 절)예요. 화면도 초안을 만들기 전 최대 330초 기다려요.
- ②가 읽는 것: 최신 `agenda_board`와 전체 발언. 돌리는 코드는 `agents/agent2.py` 그대로예요. 보드가 아직 없으면 실패로 남아요.
- ①의 기록 넘겨받기: ①이 그 회의를 끝까지 깨끗이 마쳤으면 ①의 알림과 끝까지 보류한 후보만 확인 목록에 올려요. ①이 "안 함"으로 거른 빈 담당·기한은 다시 올리지 않아요. ①이 안 돌았거나, 마무리 전에 멈췄거나(서버 재시작 등), 모델 오류나 실패한 실행이 있었으면 넘겨받지 않고 빈 담당·기한을 전부 올려요. "안 함"은 DB에 남지 않아서, 중간에 멈춘 ①의 기록만으로는 무엇을 걸렀는지 알 수 없기 때문이에요. 어느 쪽으로 돌았는지는 ② 실행 기록의 `get_assistant_record` 줄(`used`, `why`)에 남아요.
- 지난 회의 할 일(`carry_over`): 같은 모임(`series`)에서 바로 앞 회의(확정 회의록이나 보드가 있는 회의)의 할 일을 가져와요. 그 회의에 **확정 회의록**이 있으면 회의록의 할 일(제목에 "할 일"이 든 절의 줄 전부 + 다른 절의 할 일 표시 줄, 사람이 고친 담당·기한 포함)을, 없으면 마지막 `agenda_board`의 할 일을 써요. 초안 회의록은 쓰지 않아요 (앞뒤는 지난 회의록 검색과 같은 규칙: 날짜가 둘 다 있고 다르면 날짜, 같은 날이거나 날짜가 없으면 만든 순서). 모델이 오늘 발언을 보고 할 일마다 끝남·이어서·담당 정해짐·언급 없음을 고르고, "이어서"이면서 근거 줄이 실제로 있는 것만 확인 목록에 올라가요. 가져온 회의 번호·어디서 가져왔는지(`source`: `minutes` | `board`)·개수는 실행 기록의 `get_previous_todos` 줄에 남아요.
- 같은 할 일 묶기: 빈 담당·기한(`open_todo`, ①의 알림 포함)과 지난 할 일 이어서(`carry_over`)가 오늘 보드의 같은 할 일을 가리키면 저장 전에 한 항목으로 묶어요. 같은 할 일 = 근거 줄이 가장 많이 겹치는 오늘 할 일이 같음 (안 겹치거나 두 할 일과 똑같이 겹치면 묶지 않음). 먼저 나온 항목의 종류·글을 남기고, 뒤 항목의 이유는 `why`에 ` · `로 이어 붙이고 근거 줄은 합쳐요. 모델 호출은 없어요 (`agents/agent2.merge_same_todo`). 12-08 진짜 모델 실행의 확인 목록에 적용하면 3개 → 2개예요 (회원가입 건너뛰기가 ① 알림과 이어서 진행으로 두 번 나오던 것).
  - 확정 회의록이 아니라 회의 중 받아 둔 보드를 써요. 팀 RAG에는 회의록이 조각으로만 있어서 "할 일" 칸을 그대로 읽기 어렵기 때문이에요. 사람이 회의록에서 고친 할 일은 반영되지 않아요.
  - 모임이 없는 회의(화면에서 만든 회의는 아직 `series`를 보내지 않아요)나 앞선 회의에 보드가 없으면 보지 않고, 모델도 부르지 않아요.
- 기록: `wherewe_review_items`(실행할 때마다 덮어씀), `wherewe_agent_runs`(모델 호출 수·토큰), `wherewe_tool_calls`(`get_board`, `get_utterances`, `search_past_minutes`, `save_review_list`).
- 실패하면 실행 기록만 `failed`로 남고 이전 확인 목록은 그대로예요. 지난 회의록 검색만 실패하면 충돌 확인만 빠지고 나머지는 진행돼요.

### ① 회의 중 도우미 (자동 동작)
- 켜기: `WHEREWE_ASSISTANT=real`. 방식은 `WHEREWE_ASSISTANT_MODE=fixed`(기본) 또는 `agent`. 다른 것과 따로 켜요. 일꾼 수는 `WHEREWE_ASSISTANT_WORKERS`(기본 4, 한 회의는 한 번에 한 일꾼, 12-15 `LOAD_CHECK.md`). 모델·검색은 팀 설정 그대로예요.
- 흐름 (`wherewe/api/live_assistant.py`): 팀 서버가 안건 보드를 PUT해서 새로 저장되면(`stored`) → 라우터가 `on_board`로 깨우고(응답은 안 기다려요) → 일꾼 스레드 하나가 그 회의의 **가장 최신 보드 하나**만 처리해요(처리 중에 여러 장이 와도 한 번으로 합쳐요) → DB의 최신 보드·발언으로 `agent1.step(board)` → 새 알림은 `wherewe_alerts`, 새 보류는 `wherewe_rechecks`, 후보마다 내린 판단(안 함 포함)은 `wherewe_assistant_decisions`.
- 이미 처리한 보드(version이 같거나 작음)는 건너뛰고, 낡은 보드(`stale`)는 깨우지도 않아요.
- 기록: 모델을 부르거나 알림·보류가 생긴 때만 실행 기록(`assistant_fixed`/`assistant_agent`)과 도구 호출을 남겨요. 판단할 후보가 없으면 아무것도 안 남겨요. 모델 호출 수·토큰은 이번 처리분만 세요.
- 회의가 끝나면 종료 훅이 ② 앞에서 `finish`를 불러 보류 중인 후보를 알림 또는 안 함으로 마무리해요. 마무리는 판단할 게 없어도 실행 기록을 하나 만들고, 도구 호출 끝에 `end_of_meeting`(끝까지 보류로 남은 후보, 모델 오류 수)을 적어요. ②는 이 표시가 있을 때만 ①의 기록을 믿어요. 마무리가 실패해도 ②는 돌아요.
- 지난 회의록 검색은 세 칸 답변과 같은 범위예요. 검색이 실패하면 지난 회의록 근거 없이 계속해요.
- 새 발언 읽기(`scan`, 12-09부터 기본 켬, `WHEREWE_ASSISTANT_SCAN=0`이면 꺼요): 같은 처리 안에서 보드가 읽은 줄(`basedOnSeq`)까지 아직 안 읽은 발언을 6줄씩 `agent1.scan`으로 읽어요. (12-15) 보드가 안 따라와도 들어온 지 `WHEREWE_SCAN_WAIT_S`(기본 45초, 0 이면 끔)가 지난 줄은 읽어요. 발언 저장이 ① 에 줄 시각을 알리고, 그 줄의 기다림이 끝날 때 새 보드 없이 새 발언 읽기만 돌아요(`LIVE_SCAN_WAIT.md`). 6줄이 안 차면 다음 보드·기다림까지 기다리고, 회의가 끝나면 `finish`가 남은 줄을 모두 읽은 뒤 보류를 마무리해요. 팀 보드가 안건 없음으로 빼서 후보가 되지 못한 할 일(회의 끝 "할 일 정리")을 ①이 직접 보는 길이에요. 판단 기록의 종류는 `scan`(화면 "새 발언 묶음")이고, 알림은 ②에 넘기는 ① 기록에 같이 들어가요. 고정 방식에서 창 하나에 모델 1~2번이에요.
- 결정을 되풀이한 보드 할 일(12-09): 팀 보드가 정해진 결정을 할 일로 한 번 더 적은 것(근거 줄이 같은 안건 결정 근거 안 + 글 겹침 0.5 이상, 화면 회의록 초안과 같은 규칙 `tools.repeats_decision`)에는 빈 담당·기한 알림을 도구가 막아요. 회의 중 카드와 ② 확인 목록 둘 다에서 빠져요 (`REVIEW_DECISION_NOISE.md`).
- 회의마다 ①의 상태(본 후보, 보류, 판단 횟수, 낸 알림, 새 발언을 읽은 줄)는 메모리에 두고, 서버를 다시 켠 뒤 그 회의의 세션을 처음 만들 때 DB 의 판단·알림·다시 보기 기록으로 되살려요 (12-16, `ASSISTANT_RESTART.md`). 들어온 줄의 시각(45초 기다림)은 되살리지 않아요. 실행 기록의 `started_at`은 처리가 끝난 시점에 가까워요. 발언은 WhereWe `utterances` API로 DB에 저장돼 있어야 해요(없으면 근거 줄을 못 찾아 알림이 막혀요). 새 발언 읽기 알림과 보드 후보 알림이 같은 일을 가리키면, 근거 줄이 겹치거나 같은 지난 회의록 줄과의 충돌일 때만 뒤의 것을 막아요(12-09, `ALERT_DEDUP.md`). 6줄 창 경계에서 잘린 같은 일은 둘 다 날 수 있어요.

### 보드에 없는 할 일 찾기 (12-09, `WHEREWE_GAP_TODOS=real`, 기준·평가 `GAP_TODOS.md`)
- 회의가 끝나고 팀 서버가 마지막 보드를 보낸 뒤, ① 마무리·② 보다 먼저 한 번 돌아요(`RealAI.gap_todos`, `agents/gap_todos.py`). 전체 발언과 보드의 결정·할 일을 주고 모델을 1번 불러 보드에 없는 할 일을 받아요.
- 코드가 다시 검사해요: 근거 줄이 있어야 하고, 보드 할 일과 근거가 겹치거나 한 결정의 근거 안에 모두 들어가면 빼요. 담당은 근거 글에 이름이 있거나 그 사람이 "제가"라고 말했을 때만, 기한은 근거 글에 기한 표현이 있고 모델이 적은 기한이 그 글에 있을 때만 남겨요.
- 실행 기록 종류는 `gap_todos`(마이그레이션 0012)이고, 남긴 것·뺀 것과 이유·모델 답 원문은 마지막 도구 호출 `save_gap_todos` 에 있어요. 읽기는 `GET /wherewe/meetings/{id}/gap-todos` (status none | running | done | failed).
- 찾는 동안 `/settled` 가 false 라서 화면은 결과를 받은 뒤 회의록 초안을 만들어요. 초안 할 일 칸에 보드 할 일과 발언 순서대로 섞여 들어가고 "AI가 발언에서 찾음" 표시가 붙어요. 확정하면 다음 회의의 지난 할 일로 이어져요.
- 실패하면 failed 로 남고 화면은 보드 할 일만 써요. 찾는 중 표시는 메모리에만 있어 서버를 다시 켜면 기다리지 않아요.
- (12-16) 팀 처리가 상한(`WHEREWE_END_WAIT_S`, 300초) 안에 안 끝나면 끝 처리를 받은 데까지로 돌린 뒤에도 `WHEREWE_LATE_WAIT_S`(1800초)까지 더 기다려, 끝나면 마지막 보드의 새 후보만 ① 이 마무리 판단하고 ② 를 다시 돌려요. 화면은 안 고친 초안을 다시 만들어요 (`LATE_TEAM_FINISH.md`).
- (12-16) 회의 끝 처리(찾기 → ① 마무리 → ②) 중에 서버가 다시 켜지면, 켤 때 끝난 지 `WHEREWE_RECOVER_HOURS`(기본 6, 0 이면 끔) 안의 회의에서 빠진 단계만 이어서 돌려요. 팀 처리는 기다리지 않고 DB 의 마지막 보드로 돌아요 (`AFTER_END_RECOVER.md`).

### 회의 준비 조사 (12-23, `WHEREWE_PREP=real`, 기준·평가 `PREP_AGENT.md`)
- 같은 모임의 지난 할 일과 미룬 주제가 지금 어떻게 됐는지 하나씩 조사하고 다음 회의 안건을 제안해요. 안건에 넣는 것은 사람이 눌러요.
- 방식 고르기: `WHEREWE_PREP_MODE=all`(12-30부터 기본, 뒤 회의 발언을 모두 주고 한 번에 물어요. 아직 확정하지 않은 마지막 회의의 발언도 봐요. 발언이 6만 자를 넘으면 `fixed` 로 해요), `fixed`(항목당 모델 1번), `agent`(항목당 최대 7번, 모델이 찾기·줄 읽기·회의록 읽기를 골라 써요). 기본을 바꾼 근거는 개발용 결과(51/52)뿐이에요. 켜지 않으면 시험용 가짜 응답이에요.
- `POST /wherewe/prep/run {"series"}` 는 조사를 시작하고 바로 돌아와요(202, `runId`, `started`). `GET /wherewe/prep?series=` 로 진행과 결과를 읽어요 (status none | running | done | failed).
- 실행 기록 종류는 `prep_all`·`prep_agent`·`prep_fixed`(마이그레이션 0013·0014)이고, 회의가 아직 없어서 `meeting_id` 대신 `series` 에 모임 이름을 남겨요. 결과는 마지막 도구 호출 `save_prep` 에 있어요.
- 회의 RAG 색인을 쓰므로 회의록이 팀 RAG 에 들어간(ready) 회의만 봐요. `WHEREWE_PAST_SEARCH=team` 이어도 이 기능은 회의 RAG 를 써요.

### 회의 비서 (12-30, `WHEREWE_SECRETARY=real`, 설계·평가 `ASSISTANT_AGENT.md`)
- 말로 시키면 여러 회의에 흩어진 일을 모아 다음 회의를 제안해요. 제안만으로는 아무것도 저장하지 않고, 사람이 고른 것만 저장해요. 켜면 지난 일 조사도 진짜로 돌아요. 켜지 않으면 시험용 가짜 응답이에요.
- 방식: `WHEREWE_SECRETARY_MODE=fixed`(기본. 필요한 회의를 고르고 한 번에 답하기, 모델 2번) 또는 `agent`(도구를 골라 쓰며 결과를 보고 다음을 정함, 최대 12번). 개발용 결과로 정한 기본값이고 최종 평가 숫자는 없음.
- `POST /wherewe/secretary/run {"request"}` → 202 `runId` (이미 하고 있으면 409 BUSY). `GET /wherewe/secretary/{runId}` → 단계·제안·저장 결과. `POST /wherewe/secretary/{runId}/apply {"accept": ["c1"]}` → 고른 것만 저장.
- 저장할 때 지금 값을 다시 봐요. 결과는 saved / changed(그사이 바뀜) / confirmed(확정됨) / exists(같은 날 회의가 생김) / started(이미 시작함) / gone(줄이 없어짐)이고, 바뀐 것은 덮어쓰지 않아요.
- 비서가 만든 회의는 `wherewe_meetings.planned = true`(마이그레이션 0014)예요. 화면이 '예정' 회의로 받아 오고, 시작할 때 `PUT /wherewe/meetings/{id}/plan {…, "start": true}` 로 준비 화면에서 고친 안건을 올려요.
- 실행 기록 종류는 `secretary` 이고 부탁·제안·저장 결과는 도구 호출 `request`·`save_proposal`·`apply` 에 있어요. 지난 일 조사가 쓴 모델 비용은 `prep_all` 실행에 따로 남아요.

## 시험
- 회의 비서 시험: `python wherewe/tests/test_secretary.py`(DB 없음), `python wherewe/tests/test_secretary_server.py`(실제 Postgres 필요, 모델은 가짜)
- 표·API 시험 (실제 Postgres 필요, LLM 안 씀): `python wherewe/tests/test_api_db.py`
- 확정 회의록 RAG 넣기 시험 (실제 Postgres 필요, 모델·임베딩 안 씀): `python wherewe/tests/test_minutes_rag.py`
  - 팀 형식 바꾸기(팀 검사·팀 RAG가 넣는 줄), 확정 때만 보내기, 콜백(옛 version 버림, 잇기, 실패), 못 보냄·오류에도 확정 성공, 다시 보내기, 진짜 팀 접수 함수가 시험 DB 대기열에 넣음.
  - 시험 DB 주소는 `WHEREWE_TEST_DATABASE_URL` (없으면 `RAG_TEST_DATABASE_URL`). DB 이름이 `test`로 끝나지 않으면 개발 DB를 지울까 봐 멈춰요.
- 세 칸 답변 시험 (실제 Postgres 필요, 모델·검색은 가짜를 끼움): `python wherewe/tests/test_ask_real.py`
  - 검색 범위, 근거 틀린 칸 버리기, 모델 오류, 검색 오류, 회의 없이 묻기, 토큰 기록을 다뤄요. 진짜 모델과 진짜 pgvector 검색은 이 시험에서 쓰지 않아요.
- 서버 회의 RAG 시험 (실제 Postgres + pgvector 필요, 임베딩·모델은 가짜를 끼움): `python wherewe/tests/test_meeting_rag_server.py`
  - 회의록 조각에서 칸 다시 모으기, 처음 색인과 LLM 호출 수, 바뀐 것이 없으면 다시 안 하기, 발언이 늘면 그 회의만 다시 하기, 처리 중인 회의록 빼기, 질문 읽기 실패, 색인 실패 → 팀 RAG, 세 칸 답변에 연결(토큰 합산)을 다뤄요. 시험 DB의 평가용 색인(작업공간 101~)은 건드리지 않아요.
- ② 진짜 연결·종료 훅 시험 (실제 Postgres 필요, 모델·검색은 가짜를 끼움): `python wherewe/tests/test_review_real.py`
- ① 자동 동작 시험 (실제 Postgres 필요, 모델·검색은 가짜를 끼움): `python wherewe/tests/test_assistant_real.py`
  - 보드 저장→알림·기록, 중복 없음, stale 무시, 보류와 재확인, 마무리, 모델 오류, 빈 보드, 검색 범위·실패, 종료 훅 순서, 회의 분리를 다뤄요.
- 질문 답변 에이전트 시험 (DB 필요 없음, 모델·검색은 가짜): `python wherewe/tests/test_answer_agent.py`
  - 다시 찾기, 조각 번호 이어짐, 중복, 찾기 한도, 검색 없음, 칸 검사, 검색·형식·모델 오류. 서버 연결(`WHEREWE_ASK_MODE=agent`)은 `test_ask_real.py` 7번에서 봐요.
- 시험은 한 번에 하나씩 돌려요. 같은 시험 DB를 같이 쓰면 서로 표를 비워서 깨져요.
- 확인한 환경: PostgreSQL 16 (pgvector 없이). 이 표들은 vector를 쓰지 않아요. Docker의 pg17 + pgvector에서 `python -m wherewe.db.migrate`가 되는지는 아직 못 해 봤어요.

## 알아둘 것
- 팀 서버는 회의 상태를 메모리에 들고 있어서, 서버를 재시작하면 진행 중인 회의 처리는 이어지지 않아요 (DB에 쌓인 결과는 남아요).
- 서버 간 인증(`verify_internal_request`)은 팀 코드 그대로 비어 있어요 (아무나 호출할 수 있음). 개발용으로만 쓰는 이유예요.
- 팀 서버는 화자를 구분하지 않아서, `wherewe_utterances.speaker`는 지금 채우지 않아요.
- 이 저장소에는 배포용 이미지(`Dockerfile`)와 CI가 없어요. 팀 배포(CN팀 ECR) 전용이라 팀 변경을 가져올 때 뺐어요. 지금은 서버를 컴퓨터에서 직접 띄우는 용도예요.

## 질문 답변: 고정 방식 vs 에이전트 비교 (실행기)
- 실행기: `python -m wherewe.eval.ask_compare --split dev|final --mode fixed|agent --provider openai` (`wherewe/eval/ask_compare.py`). 질문·채점·판정 프롬프트는 `run_eval.py`와 같고 방식만 바꿔요. `out/replay/<회의>/boards.jsonl`(재생한 보드)이 있어야 해요.
- 개발용(`dev`) 질문 7개로만 에이전트 프롬프트를 다듬을 수 있어요. 최종(`final`) 43개는 에이전트로 **한 번만** 돌려요(끝나면 `DONE`으로 잠기고 `--force`로만 다시). 고정 방식은 이미 돌린 최종 결과를 `--baseline out/eval/final/answers.json`으로 받아 나란히 봐요.
- 보고: 칸 구분·답 정확도·근거 일치·없음 정확도(분자/분모), 코드가 버린 칸, 모델 호출 수·토큰·달러, 찾기 횟수 분포, 결과가 달라진 질문 목록.
- `--provider echo`는 모델 없이 모양만 확인해요(결과 폴더 이름에 `-echo`가 붙어 진짜 결과와 안 섞여요).
