"""Session-scoped PostgreSQL mutex for a single cloud Paddle Sandbox worker.

Use a dedicated engine connection: the fulfillment pipeline commits between
stages, which would release a transaction-scoped lock too early.
"""
from contextlib import contextmanager

from sqlalchemy import text

from app.db.session import engine

# Unique signed 64-bit advisory lock identifier for this worker.
WORKER_LOCK_ID = 4926332107791064


@contextmanager
def exclusive_paddle_worker():
    if engine.dialect.name != "postgresql":
        raise RuntimeError("Paddle cloud worker requires PostgreSQL")
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        acquired = bool(conn.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": WORKER_LOCK_ID}))
        try:
            yield acquired
        finally:
            if acquired:
                released = conn.scalar(text("SELECT pg_advisory_unlock(:key)"), {"key": WORKER_LOCK_ID})
                if not released:
                    conn.invalidate()
                    raise RuntimeError("Paddle worker lock was not held at release")
