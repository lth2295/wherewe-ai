# WhereWe (내가 만든 부분)

이 폴더는 팀 AI 서비스(`nineouting-ai-service`) 위에 **내가 얹은 것**이다. 폴더 밖의 코드는 팀이 만든 것이고, 여기서는 고치지 않는다. 전체 설명과 평가 결과는 저장소 루트 `README.md`에 있다.

| 폴더 | 내용 |
|---|---|
| `agents/` | 도구 9개, ① 회의 중 도우미, ② 마무리 확인, 세 칸 답변, 지난 회의록 검색, 프롬프트 |
| `eval/` | 평가 하네스 (`run_eval.py`, 개발용/최종 분리) |
| `db/` | WhereWe 표(`wherewe_*`) 마이그레이션과 DB 접속 |
| `api/` | 서버 라우터(팀 AI 서버의 결과 받기 + 화면용 API: 회의·발언·보드·① 알림과 [도움 안 됨]·② 확인 목록과 확인 표시·질문·회의록·실행 기록)와 시험용 가짜 AI 자리(세 칸 답변·②·① 자동 동작은 진짜로 바꿀 수 있음) |
| `replay/` | 가상 회의 재생기와 채점, 떠 있는 서버로 흘려보내는 스크립트 |
| `data/synthetic/` | 가상 회의 10회(대본, 정답 라벨), 질문 50개, 팀 RAG 형식의 확정 회의록 10개 |
| `data/tools/` | 위 데이터를 만드는 스크립트 (`make_minutes.py`는 라벨에서 회의록을 뽑는다) |
| `docs/ROADMAP.md` | 마지막 1주 계획 (포트폴리오 목적, 팀 프로젝트에 없던 것, 화면 기획서 v4 대조, 범위 밖, 진행 상황) |
| `docs/EVAL_CRITERIA.md` | 답변 평가 기준 (고정본) |
| `docs/RETRIEVAL_EVAL*.md`, `docs/ANSWER_EVAL_RAG.md`, `docs/REVIEW_SERVER_EVAL*.md` | 검색 평가 v2~v5, 답변 팀 대 회의 RAG, ② 서버 방식 1·2차의 기준(고정본)과 결과 |
| `docs/MEETING_RAG.md`, `docs/RETRIEVAL_EXPERIMENTS.md` | 회의 RAG 설계·남은 한계, 검색 실험 기록 |
| `docs/DB_AND_SERVER.md` | DB·서버 실행 방법, 표와 API 설명 |
| `tests/` | 시험 코드 |

모든 데이터는 가상이다. 실제 회의나 사람과 무관하다.
