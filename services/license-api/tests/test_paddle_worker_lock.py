from unittest.mock import MagicMock

import pytest

from app.services import paddle_worker_lock as lock


@pytest.mark.parametrize("host,expected", [
    ("ep-lively-water-a1b2.us-east-1.aws.neon.tech", "ep-lively-water-a1b2.us-east-1.aws.neon.tech"),
    ("ep-lively-water-a1b2-pooler.us-east-1.aws.neon.tech", "ep-lively-water-a1b2.us-east-1.aws.neon.tech"),
])
def test_worker_lock_uses_direct_neon_host(host, expected):
    url = lock.direct_lock_url(
        f"postgresql+psycopg://user:password@{host}/kenjibalance_paddle_test?sslmode=require"
    )
    assert url.host == expected
    assert url.database == "kenjibalance_paddle_test"
    assert url.query["sslmode"] == "require"


@pytest.mark.parametrize("uri", [
    "postgresql+psycopg://user:password@other.example.com/kenjibalance_paddle_test",
    "postgresql+psycopg://user:password@ep-abc.aws.neon.tech/kenji_license",
    "sqlite+pysqlite:///:memory:",
])
def test_worker_lock_refuses_unsafe_hosts_or_databases(uri):
    with pytest.raises(ValueError):
        lock.direct_lock_url(uri)


def test_live_worker_lock_converts_pooler_using_pinned_direct_host():
    url = lock.direct_lock_url(
        "postgresql+psycopg://user:password@ep-live-unique-pooler.neon.tech/neondb?sslmode=require",
        live=True,
        live_database_name="neondb",
        live_database_host="ep-live-unique.neon.tech",
    )
    assert url.host == "ep-live-unique.neon.tech"
    assert url.database == "neondb"
    assert url.query["sslmode"] == "require"


def test_live_worker_lock_rejects_wrong_pooler_identity():
    with pytest.raises(ValueError, match="does not match configured identity"):
        lock.direct_lock_url(
            "postgresql+psycopg://user:password@ep-other-pooler.neon.tech/neondb",
            live=True,
            live_database_name="neondb",
            live_database_host="ep-live-unique.neon.tech",
        )


def test_live_worker_lock_accepts_configured_generic_database_and_pinned_host():
    url = lock.direct_lock_url(
        "postgresql+psycopg://user:password@ep-live-unique.neon.tech/neondb?sslmode=require",
        live=True,
        live_database_name="neondb",
        live_database_host="ep-live-unique.neon.tech",
    )
    assert url.host == "ep-live-unique.neon.tech"
    assert url.database == "neondb"
    assert url.query["sslmode"] == "require"


@pytest.mark.parametrize(("database_url", "database_name", "database_host"), [
    (
        "postgresql+psycopg://user:password@ep-live-unique.neon.tech/neondb",
        "neondb",
        None,
    ),
    (
        "postgresql+psycopg://user:password@ep-other.neon.tech/neondb",
        "neondb",
        "ep-live-unique.neon.tech",
    ),
    (
        "postgresql+psycopg://user:password@ep-live-unique-pooler.neon.tech/neondb",
        "neondb",
        "ep-live-unique-pooler.neon.tech",
    ),
    (
        "postgresql+psycopg://user:password@ep-live-unique.neon.tech/other_db",
        "neondb",
        "ep-live-unique.neon.tech",
    ),
])
def test_live_worker_lock_rejects_unpinned_or_mismatched_identity(
    database_url, database_name, database_host
):
    with pytest.raises(ValueError):
        lock.direct_lock_url(
            database_url,
            live=True,
            live_database_name=database_name,
            live_database_host=database_host,
        )


def test_worker_lock_acquires_and_releases_on_same_connection(monkeypatch):
    settings = MagicMock()
    settings.database_url = (
        "postgresql+psycopg://user:password@ep-example-pooler.aws.neon.tech/"
        "kenjibalance_paddle_test?sslmode=require"
    )
    monkeypatch.setattr(lock, "get_settings", lambda: settings)

    connection = MagicMock()
    connection.scalar.side_effect = [True, True]
    connection.execution_options.return_value = connection
    engine = MagicMock()
    engine.connect.return_value.execution_options.return_value.__enter__.return_value = connection
    created = []

    def fake_engine(url, **kwargs):
        created.append((url, kwargs))
        return engine

    monkeypatch.setattr(lock, "create_engine", fake_engine)
    with lock.exclusive_paddle_worker() as acquired:
        assert acquired
    assert created[0][0].host == "ep-example.aws.neon.tech"
    assert connection.scalar.call_count == 2
    engine.dispose.assert_called_once()


def test_live_worker_lock_uses_configured_database_and_exact_direct_host(monkeypatch):
    settings = MagicMock()
    settings.environment = "production"
    settings.paddle_sandbox = False
    settings.database_url = (
        "postgresql+psycopg://user:password@ep-live-unique-pooler.neon.tech/neondb"
    )
    settings.paddle_live_database_name = "neondb"
    settings.paddle_live_database_host = "ep-live-unique.neon.tech"
    monkeypatch.setattr(lock, "get_settings", lambda: settings)

    connection = MagicMock()
    connection.scalar.side_effect = [True, True]
    connection.execution_options.return_value = connection
    engine = MagicMock()
    engine.connect.return_value.execution_options.return_value.__enter__.return_value = connection
    created = []
    monkeypatch.setattr(
        lock, "create_engine",
        lambda url, **kwargs: (created.append(url) or engine),
    )

    with lock.exclusive_paddle_worker() as acquired:
        assert acquired
    assert created[0].database == "neondb"
    assert created[0].host == "ep-live-unique.neon.tech"
    engine.dispose.assert_called_once()


def test_worker_lock_busy_never_unlocks(monkeypatch):
    settings = MagicMock()
    settings.database_url = "postgresql+psycopg://user:password@ep-example.aws.neon.tech/kenjibalance_paddle_test"
    monkeypatch.setattr(lock, "get_settings", lambda: settings)
    connection = MagicMock()
    connection.scalar.return_value = False
    connection.execution_options.return_value = connection
    engine = MagicMock()
    engine.connect.return_value.execution_options.return_value.__enter__.return_value = connection
    monkeypatch.setattr(lock, "create_engine", lambda *args, **kwargs: engine)

    with lock.exclusive_paddle_worker() as acquired:
        assert not acquired
    connection.scalar.assert_called_once()
    engine.dispose.assert_called_once()


def test_worker_lock_invalidates_connection_if_unlock_is_lost(monkeypatch):
    settings = MagicMock()
    settings.database_url = "postgresql+psycopg://user:password@ep-example.aws.neon.tech/kenjibalance_paddle_test"
    monkeypatch.setattr(lock, "get_settings", lambda: settings)
    connection = MagicMock()
    connection.scalar.side_effect = [True, False]
    connection.execution_options.return_value = connection
    engine = MagicMock()
    engine.connect.return_value.execution_options.return_value.__enter__.return_value = connection
    monkeypatch.setattr(lock, "create_engine", lambda *args, **kwargs: engine)

    with pytest.raises(RuntimeError, match="advisory lock lost"):
        with lock.exclusive_paddle_worker() as acquired:
            assert acquired
    connection.invalidate.assert_called_once()
    engine.dispose.assert_called_once()
