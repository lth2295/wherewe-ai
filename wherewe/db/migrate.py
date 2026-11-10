"""wherewe/db/migrations/*.sql 을 이름 순으로 한 번씩 적용한다 (팀 rag.migrate 와 같은 방식).

실행: python -m wherewe.db.migrate          (WHEREWE_DATABASE_URL 또는 RAG_DATABASE_URL)
      python -m wherewe.db.migrate --test   (WHEREWE_TEST_DATABASE_URL 또는 RAG_TEST_DATABASE_URL)
적용 기록은 wherewe_schema_migrations 표에 남긴다. 파일 하나가 트랜잭션 하나다.
"""
import sys
from pathlib import Path

MIGRATIONS = Path(__file__).parent / "migrations"
_LOCK_KEY = 74_201_017          # 팀 rag(…016)와 다른 값. 여러 곳에서 동시에 실행해도 한 번만 적용되게 (pg_advisory_lock)


def migrate(conn) -> list[str]:
    """적용한 파일 이름 목록을 돌려준다. conn 은 autocommit 연결."""
    conn.execute("SELECT pg_advisory_lock(%s)", (_LOCK_KEY,))
    try:
        conn.execute("""CREATE TABLE IF NOT EXISTS wherewe_schema_migrations (
                          version    text        PRIMARY KEY,
                          applied_at timestamptz NOT NULL DEFAULT now())""")
        applied = {r[0] for r in conn.execute("SELECT version FROM wherewe_schema_migrations")}
        done = []
        for path in sorted(MIGRATIONS.glob("*.sql")):
            if path.stem in applied:
                continue
            with conn.transaction():
                conn.execute(path.read_text(encoding="utf-8"))
                conn.execute("INSERT INTO wherewe_schema_migrations (version) VALUES (%s)", (path.stem,))
            done.append(path.stem)
        return done
    finally:
        conn.execute("SELECT pg_advisory_unlock(%s)", (_LOCK_KEY,))


def main(argv=None):
    from .db import connect

    argv = sys.argv[1:] if argv is None else argv
    with connect(test="--test" in argv) as conn:
        done = migrate(conn)
    print(f"적용: {', '.join(done)}" if done else "적용할 마이그레이션 없음")


if __name__ == "__main__":
    main()
