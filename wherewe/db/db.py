"""WhereWe DB 접속. 주소는 환경변수로만 받고, 주소에 비밀번호가 있으니 출력하지 않는다.

WHEREWE_DATABASE_URL 이 있으면 그것을, 없으면 팀 RAG 와 같은 RAG_DATABASE_URL 을 쓴다 (루트 .env 하나로 통일).
시험용은 WHEREWE_TEST_DATABASE_URL, 없으면 RAG_TEST_DATABASE_URL.
"""
import os

DATABASE_ENVS = ("WHEREWE_DATABASE_URL", "RAG_DATABASE_URL")
TEST_DATABASE_ENVS = ("WHEREWE_TEST_DATABASE_URL", "RAG_TEST_DATABASE_URL")


def database_url(env=None, test=False):
    env = os.environ if env is None else env
    return next((env[k] for k in (TEST_DATABASE_ENVS if test else DATABASE_ENVS) if env.get(k)), None)


def connect(url=None, test=False):
    """autocommit 연결. 트랜잭션은 conn.transaction() 으로 연다."""
    import psycopg

    url = url or database_url(test=test)
    if not url:
        names = " 또는 ".join(TEST_DATABASE_ENVS if test else DATABASE_ENVS)
        raise RuntimeError(f"환경변수 {names} 가 없음")
    return psycopg.connect(url, autocommit=True)


def make_pool(url=None, min_size=1, max_size=5):
    """서버가 쓰는 연결 풀 (autocommit). 닫을 때 pool.close()."""
    from psycopg_pool import ConnectionPool

    url = url or database_url()
    if not url:
        raise RuntimeError(f"환경변수 {' 또는 '.join(DATABASE_ENVS)} 가 없음")
    pool = ConnectionPool(url, min_size=min_size, max_size=max_size, kwargs={"autocommit": True}, open=False)
    pool.open(wait=True, timeout=10)
    return pool


class LazyPool:
    """처음 쓸 때 연결 풀을 연다. DB 가 아직 안 떠 있어도 서버는 먼저 뜨고, 그 요청만 503 으로 답하게 하려는 것."""

    def __init__(self, url=None):
        self.url = url
        self._pool = None

    def connection(self):
        if self._pool is None:
            self._pool = make_pool(self.url)
        return self._pool.connection()

    def close(self):
        if self._pool is not None:
            self._pool.close()
            self._pool = None
