import pytest
from sqlalchemy.orm import Session

from app.services.paddle_worker_watch import watch


def sandbox(settings):
    return settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "database_url": "postgresql+psycopg://localhost/kenjibalance_paddle_test",
    })


def test_bounded_readonly_cycles(db, settings):
    ticks = []
    def session_factory():
        class TestContext:
            def __enter__(self):
                return db
            def __exit__(self, *_):
                return False
        return TestContext()
    result = watch(
        sandbox(settings), cycles=3, interval=5,
        sleep_fn=ticks.append, session_factory=session_factory,
    )
    assert result == [{"queued": 0, "ready": 0, "processed": 0, "sent": 0}] * 3
    assert ticks == [5, 5]


@pytest.mark.parametrize("cycles,interval", [(0, 5), (101, 5), (3, 0), (3, 3601)])
def test_invalid_intervals_rejected(settings, cycles, interval):
    with pytest.raises(ValueError):
        watch(sandbox(settings), cycles=cycles, interval=interval)


def test_watch_refuses_email_without_explicit_execution(settings):
    with pytest.raises(ValueError, match="--execute"):
        watch(sandbox(settings), send_emails=True)


def test_watch_refuses_non_sandbox(settings):
    with pytest.raises(ValueError):
        watch(settings)
