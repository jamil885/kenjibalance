"""Hold a PostgreSQL session advisory lock on a direct Neon connection.

Neon's pooled endpoint uses transaction pooling. Session advisory locks can
be acquired and released on different server backends there, so the mutex
must never run through a -pooler host. The fulfillment Session can still
use its normal database connection and commit between pipeline stages.
"""
from contextlib import contextmanager
import logging

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

from app.config import get_settings

logger = logging.getLogger(__name__)

WORKER_LOCK_ID = 4926332107791064
SANDBOX_DATABASE_NAME = "kenjibalance_paddle_test"
DEFAULT_LIVE_DATABASE_NAME = "neondb"


def direct_lock_url(
    database_url: str,
    *,
    live: bool = False,
    live_database_name: str = DEFAULT_LIVE_DATABASE_NAME,
    live_database_host: str | None = None,
):
    """Return a direct Neon URL after validating the configured environment.

    Sandbox retains its fixed isolated database identity and may normalize a
    Neon pooler hostname to its direct endpoint. Live validates the configured
    direct hostname against the URL hostname after removing the pooler suffix.
    The returned URL always uses the direct hostname.
    """
    url = make_url(database_url)
    host = (url.host or "").lower()
    if not url.drivername.startswith("postgresql"):
        raise ValueError("PostgreSQL is required for worker locking")

    required_db = live_database_name if live else SANDBOX_DATABASE_NAME
    if url.database != required_db:
        raise ValueError("Worker lock requires isolated Paddle environment database")
    if not host.endswith(".neon.tech"):
        raise ValueError("Worker lock requires Neon")

    if live:
        expected_host = (live_database_host or "").strip().lower()
        if not expected_host:
            raise ValueError("Live worker lock requires a pinned Neon hostname")
        if expected_host and "-pooler" in expected_host:
            raise ValueError("Live worker lock hostname must be direct, not pooled")
        if "-pooler." in host:
            host = host.replace("-pooler.", ".", 1)
        elif "-pooler" in host:
            raise ValueError("Refusing pooled PostgreSQL advisory lock connection")
        if expected_host and host != expected_host:
            raise ValueError("Live worker lock hostname does not match configured identity")
    else:
        # Sandbox may be configured with Neon’s pooled URL; session locks
        # must instead use the matching direct endpoint.
        if "-pooler." in host:
            host = host.replace("-pooler.", ".", 1)
        if "-pooler" in host:
            raise ValueError("Refusing pooled PostgreSQL advisory lock connection")

    return url.set(host=host)


@contextmanager
def exclusive_paddle_worker():
    settings = get_settings()
    live = settings.environment == "production" and not settings.paddle_sandbox
    url = direct_lock_url(
        settings.database_url,
        live=live,
        live_database_name=getattr(
            settings, "paddle_live_database_name", DEFAULT_LIVE_DATABASE_NAME
        ),
        live_database_host=getattr(settings, "paddle_live_database_host", None),
    )
    # NullPool + a dedicated direct connection ensure a stable backend PID
    # across separate lock/unlock SQL statements. AUTOCOMMIT avoids an idle
    # transaction while external payment checks are running.
    lock_engine = create_engine(url, poolclass=NullPool, pool_pre_ping=True)
    try:
        with lock_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
            acquired = bool(conn.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": WORKER_LOCK_ID}))
            if acquired:
                logger.warning("Paddle worker advisory lock acquired")
            else:
                logger.warning("Paddle worker advisory lock busy; skipping execution")
            try:
                yield acquired
            finally:
                if acquired:
                    released = conn.scalar(text("SELECT pg_advisory_unlock(:key)"), {"key": WORKER_LOCK_ID})
                    if not released:
                        logger.error("Paddle worker advisory lock release failed")
                        conn.invalidate()
                        raise RuntimeError("Paddle worker advisory lock lost; inspect Neon direct connection")
                    logger.warning("Paddle worker advisory lock released successfully")
    finally:
        lock_engine.dispose()
