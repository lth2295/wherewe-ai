"""WhereWe 서버 진입점.

실행(저장소 루트에서): uvicorn wherewe.api.app:app --reload
팀 서버(server/main.py)를 고치지 않고 그대로 불러와서, 그 앱에 WhereWe 라우터를 얹는다.
  - 팀 쪽 수신 API(/internal/meetings/{id}/batches 등)는 그대로 열린다
  - 팀 서버가 PUT 하는 결과는 BACKEND_BASE_URL 로 나가므로, 이 서버 주소(예: http://127.0.0.1:8000)로 두면 DB 에 쌓인다
DB 주소는 WHEREWE_DATABASE_URL, 없으면 RAG_DATABASE_URL (루트 .env 하나). 처음 한 번 python -m wherewe.db.migrate 가 필요하다.
"""
from server.main import app          # 팀 앱 (요약·안건 보드·RAG·회의록 초안). 저장소 루트가 import 경로에 있어야 한다

import os

from wherewe.db.db import LazyPool
from .routes import make_router

pool = LazyPool()
ai = None                                   # None 이면 시험용 가짜(FakeAI)
if os.environ.get("WHEREWE_ASK") == "real":  # 세 칸 답변만 진짜로 (모델·검색은 팀 rag 설정을 따른다). ①② 는 아직 가짜
    from .real_ai import RealAI
    ai = RealAI()
app.include_router(make_router(pool, ai=ai))
