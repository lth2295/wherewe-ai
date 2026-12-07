# 팀 저장소와의 관계

이 저장소는 팀 AI 서비스([nineOuting/nineouting-ai-service](https://github.com/nineOuting/nineouting-ai-service), 원격 이름 `upstream`) 위에
**팀에 없는 AI 기술을 혼자 덧붙인** 개인 프로젝트다. 무엇이 팀 것이고 무엇이 내 것인지, 팀 변경을 어떻게 가져오는지 적는다.

## 경계

| 구분 | 위치 | 규칙 |
|---|---|---|
| 내 것 | `wherewe/`, `frontend/`, `docs/TEAM_SYNC.md` | 자유롭게 고친다 |
| 팀 것 | `summary/`, `minutes/`, `rag/`, `server/`, `shared/`, `docs/api/`, `docs/eval/`, `examples/` | **고치지 않는다.** 읽고 불러 쓰기만 한다 |
| 둘이 같이 쓰는 것 | `README.md`, `.env.example`, `.gitignore` | 팀 변경을 가져올 때 충돌이 나는 곳. 아래 규칙대로 합친다 |
| 팀 README 보관 | `docs/TEAM_SERVICE_README.md` | 팀 `README.md` 를 그대로 복사해 둔다 |

팀 코드를 부르는 곳은 `wherewe/team_api.py` 에 모았다(LLM·검색·저장). 팀 API 가 바뀌면 이 파일만 고친다.

## 뺀 것 (CN팀 배포 전용)

팀 이미지를 CN팀 ECR 에 올리고 infra PR 을 만드는 파일이다. 이 저장소에는 그 권한이 없어서, 남겨 두면 main 푸시와 PR 마다 CI 가 실패한다.

- `.github/` (이미지 빌드·Trivy·릴리스 CI와 스크립트)
- `Dockerfile`, `.dockerignore`, `collect_runtime.py`
- `docs/DEV-ECR.md`

로컬 시험 DB(`rag/docker-compose.yml`)는 내가 쓰므로 남긴다.

## 팀 변경 가져오기

```bash
git fetch upstream
git switch main && git pull --ff-only origin main
git switch -c chore/sync-team-YYYYMMDD
git merge upstream/main
```

1. **충돌 정리**
   - `README.md`: 내 것 유지 → `git checkout --ours README.md`, 팀 것은 `git show upstream/main:README.md > docs/TEAM_SERVICE_README.md`
   - `.env.example`: 팀 설정 블록 아래에 WhereWe 블록을 두고 둘 다 살린다. 켜진 키(`KEY=`)가 두 번 나오지 않게 확인
   - 위 "뺀 것" 파일을 팀이 고쳤으면 수정/삭제 충돌이 난다 → `git rm` 으로 다시 뺀다
2. **팀 API 확인**: `git diff <지난 기준점> upstream/main -- rag/search.py rag/store.py shared/llm.py rag/db.py rag/embedding.py rag/loaders/minutes.py server/` 를 보고 `wherewe/team_api.py` 를 맞춘다
3. **마이그레이션**: `set -a; . ./.env; set +a` 후 `python -m rag.migrate --test` (시험 DB), `python -m rag.migrate` (개발 DB)
4. **시험**: `python wherewe/tests/test_*.py` 각각, `pytest wherewe/tests`. 실제 저장·검색은 `RAG_DATABASE_URL=$RAG_TEST_DATABASE_URL python wherewe/data/tools/baseline_vector.py` 로 확인
5. 아래 "기준점 기록"에 이번 upstream 커밋을 적는다

### 기준점 기록

| 날짜 | upstream 커밋 | 비고 |
|---|---|---|
| (처음) | `a58873f` | 팀 PR #46 |
| 2026-12-07 | `43871b0` | 팀 PR #144, 216커밋. `rag.llm`→`shared.llm`, 검색·저장 인자 변경, 마이그레이션 0003~0005 |

## 팀에 이미 있는 것과 내가 더한 것

팀도 계속 기능을 늘리고 있어서 겹치는 부분이 생긴다. 겹치는 곳에서는 **무엇이 다른지**를 분명히 한다.

| 영역 | 팀 (2026-12 기준) | 내가 더한 것 |
|---|---|---|
| 질문 답변 | 회의 중 챗봇 `/chat`·`/chat/stream`. 규칙 21개를 지시문(chat-v7)에 쓰고, 코드는 근거 번호가 넘긴 범위 안인지만 본다 | 세 칸 답변. **칸마다 근거 번호와 숫자·「」 말이 실제 근거와 맞는지 코드가 검사하고, 어긋난 칸은 버린다.** 에이전트 방식(다시 찾기 최대 3번)과 고정 방식을 비용까지 비교 |
| 결정 확인 | 안건 상태의 "확인 필요": 한 회의 안에서 정한 결정을 뒤집는 신호 | ① 회의 중 도우미: **지난 회의록과의 충돌**, 담당·기한 빈칸. 알림·보류·안 함을 이유와 함께 남김 |
| 회의 뒤 | 회의록 초안, STT 오인식 교정 | ② 마무리 확인 목록 (초안 문장은 건드리지 않음) |
| RAG 검색 | 벡터 검색 하나 (키워드·재순위·유사도 하한 없음) | 벡터·BM25·하이브리드·리랭크를 같은 질문으로 비교 → 차이가 작아 벡터 유지, 약점은 말바꿈 질문 ([RETRIEVAL_EXPERIMENTS](../wherewe/docs/RETRIEVAL_EXPERIMENTS.md)) |
| 평가 | 기능별 평가 도구 (`eval_chat`, `eval_answer`, 요약 ragas) | 기능 셋을 **기준을 먼저 고정하고 최종 세트로 한 번만** 재는 하네스. 미달도 그대로 적음 |
| 화면 | 팀 `front` | 화면 설계 v2 를 그대로 옮긴 `frontend/` (가짜 데이터) |

RAG 파이프라인(적재·조각 나누기·임베딩·pgvector 검색)은 **팀이 만든 것**이다. 내가 더한 것은 그 위의 검색 방식 측정, 다시 찾는 에이전트, 답의 근거 검사다.
