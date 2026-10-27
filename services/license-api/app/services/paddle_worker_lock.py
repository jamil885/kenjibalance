"""Hold a PostgreSQL session advisory lock on a *direct* Neon connection.

Neon's pooled endpoint uses transaction pooling. Session advisory locks can
be acquired and released on different server backends there, so the mutex
must never run through a -pooler host. The fulfillment Session can still
use its normal database connection and commit between pipeline stages.
"""
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from app.config import get_settings

WORKER_LOCK_ID = 4926332107791064


def direct_lock_url(database_url: str, *, live: bool = False):
    url = make_url(database_url)
    host = (url.host or "").lower()
    if not url.drivername.startswith("postgresql"):
        raise ValueError("PostgreSQL is required for worker locking")
    required_db = "kenjibalance_paddle_prod" if live else "kenjibalance_paddle_test"
    if url.database != required_db:
        raise ValueError("Worker lock requires isolated Paddle environment database")
    if not host.endswith(".neon.tech"):
        raise ValueError("Worker lock requires Neon Sandbox")
    # Neon pooler hostname: ep-abc-pooler.region.aws.neon.tech.
    # The direct endpoint for the same compute is ep-abc.region.aws.neon.tech.
    if "-pooler." in host:
        host = host.replace("-pooler.", ".", 1)
    if "-pooler" in host:
        raise ValueError("Refusing pooled PostgreSQL advisory lock connection")
    return url.set(host=host)


@contextmanager
def exclusive_paddle_worker():
    settings = get_settings()
    live = settings.environment == "production" and not settings.paddle_sandbox
    url = direct_lock_url(settings.database_url, live=live)
    # NullPool + a dedicated direct connection ensure a stable backend PID
    # across separate lock/unlock SQL statements. AUTOCOMMIT avoids an idle
    # transaction while external payment checks are running.
    lock_engine = create_engine(url, poolclass=NullPool, pool_pre_ping=True)
    try:
        with lock_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            acquired = bool(conn.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": WORKER_LOCK_ID}))
            try:
                yield acquired
            finally:
                if acquired:
                    released = conn.scalar(text("SELECT pg_advisory_unlock(:key)"), {"key": WORKER_LOCK_ID})
                    if not released:
                        conn.invalidate()
                        raise RuntimeError("Paddle worker advisory lock lost; inspect Neon direct connection")
    finally:
        lock_engine.dispose()
