import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401
from app.db.base import Base

from app.config import get_settings
from app.db.session import get_db
from app.main import app


@pytest.fixture
def client(settings):
    cfg = settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "paddle_cloud_worker_enabled": True,
        "paddle_api_key": "pdl_sdbx_apikey_example",
        "database_url": "postgresql+psycopg://user:password@ep-example.aws.neon.tech/kenjibalance_paddle_test",
        "paddle_worker_http_secret": "test-scheduler-token-strong-00000000000",
    })
    app.dependency_overrides[get_settings] = lambda: cfg
    # TestClient serves synchronous endpoints in worker threads. Share a single
    # in-memory SQLite connection across threads and disable thread affinity.
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    def override_db():
        with Session(engine, expire_on_commit=False) as db:
            yield db
    app.dependency_overrides[get_db] = override_db
    try:
        yield TestClient(app), cfg
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_preview_requires_correct_token(client):
    http, cfg = client
    path = "/v1/internal/paddle-worker/preview"
    assert http.post(path).status_code == 401
    assert http.post(path, headers={"X-Worker-Token": "wrong"}).status_code == 401
    good = http.post(path, headers={"X-Worker-Token": cfg.paddle_worker_http_secret})
    assert good.status_code == 200
    assert good.json() == {
        "status": "preview", "queued": 0, "ready": 0, "processed": 0, "sent": 0
    }


@pytest.mark.parametrize("override", [
    {"environment": "production"},
    {"paddle_sandbox": False},
    {"paddle_cloud_worker_enabled": False},
    {"database_url": "postgresql+psycopg://user:password@ep-example.aws.neon.tech/kenji_license"},
])
def test_preview_rejects_unsafe_environment(client, override):
    http, cfg = client
    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(update=override)
    response = http.post("/v1/internal/paddle-worker/preview", headers={
        "X-Worker-Token": cfg.paddle_worker_http_secret
    })
    assert response.status_code == 503


def test_preview_is_not_a_get_endpoint(client):
    http, _ = client
    assert http.get("/v1/internal/paddle-worker/preview").status_code == 405


def test_execute_disabled_by_default(client):
    http, cfg = client
    path = "/v1/internal/paddle-worker/execute"
    assert http.post(path).status_code == 401
    assert http.post(path, headers={"X-Worker-Token": "wrong"}).status_code == 401
    response = http.post(path, headers={"X-Worker-Token": cfg.paddle_worker_http_secret})
    assert response.status_code == 503


def test_execute_uses_exclusive_lock_and_never_sends_email(client, monkeypatch):
    from contextlib import contextmanager
    from app.api import paddle_worker

    http, cfg = client
    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(update={
        "paddle_worker_http_execute_enabled": True,
    })

    @contextmanager
    def fake_lock():
        yield True

    calls = []
    def fake_run(db, settings, verifier=None, *, execute=False, send_emails=False):
        calls.append((execute, send_emails))
        return {"queued": 1, "ready": 1, "processed": 1, "sent": 0}

    monkeypatch.setattr(paddle_worker, "exclusive_paddle_worker", fake_lock)
    monkeypatch.setattr(paddle_worker, "run_once", fake_run)
    response = http.post("/v1/internal/paddle-worker/execute", headers={
        "X-Worker-Token": cfg.paddle_worker_http_secret
    })
    assert response.status_code == 200
    assert response.json()["status"] == "processed"
    assert calls == [(True, False)]


def test_execute_busy_does_not_process(client, monkeypatch):
    from contextlib import contextmanager
    from app.api import paddle_worker

    http, cfg = client
    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(update={
        "paddle_worker_http_execute_enabled": True,
    })

    @contextmanager
    def busy_lock():
        yield False

    monkeypatch.setattr(paddle_worker, "exclusive_paddle_worker", busy_lock)
    monkeypatch.setattr(
        paddle_worker, "run_once",
        lambda *args, **kwargs: pytest.fail("Busy execution processed a purchase"),
    )
    response = http.post("/v1/internal/paddle-worker/execute", headers={
        "X-Worker-Token": cfg.paddle_worker_http_secret
    })
    assert response.status_code == 200
    assert response.json()["status"] == "busy"
