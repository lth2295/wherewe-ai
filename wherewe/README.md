# WhereWe (내가 만든 부분)

이 폴더는 포크한 팀 AI 서비스(`nineouting-ai-service`) 위에 **내가 얹은 것**이다. 폴더 밖의 코드는 팀이 만든 것이고, 여기서는 고치지 않는다.

| 폴더 | 내용 |
|---|---|
| `data/synthetic/` | 가상 회의 10회(대본, 정답 라벨), 질문 50개, 팀 RAG 형식의 확정 회의록 10개 |
| `data/tools/` | 위 데이터를 만드는 스크립트 (`make_minutes.py`는 라벨에서 회의록을 뽑는다) |
| `docs/EVAL_CRITERIA.md` | 평가 기준 (고정본) |
| `tests/` | 데이터 검사. `python -m pytest wherewe/tests -q` |

모든 데이터는 가상이다. 실제 회의나 사람과 무관하다.
