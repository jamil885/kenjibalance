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


def test_deliver_rejects_unauthorized_and_disabled(client):
    http, cfg = client
    path = "/v1/internal/paddle-worker/deliver"
    assert http.post(path).status_code == 401
    assert http.post(path, headers={"X-Worker-Token": "wrong"}).status_code == 401
    assert http.post(path, headers={
        "X-Worker-Token": cfg.paddle_worker_http_secret
    }).status_code == 503


def test_deliver_refuses_unsafe_or_missing_mail_config(client):
    http, cfg = client
    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(update={
        "paddle_worker_http_delivery_enabled": True,
        "email_delivery": "disabled",
    })
    response = http.post("/v1/internal/paddle-worker/deliver", headers={
        "X-Worker-Token": cfg.paddle_worker_http_secret
    })
    assert response.status_code == 503


def test_deliver_empty_queue_does_not_construct_sender(client, monkeypatch):
    from contextlib import contextmanager
    from app.api import paddle_worker

    http, cfg = client
    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(update={
        "paddle_worker_http_delivery_enabled": True,
        "email_delivery": "nitrosend",
        "nitrosend_api_key": "nitrosend_test_key",
        "nitrosend_from": "hello@example.com",
    })

    @contextmanager
    def fake_lock():
        yield True

    monkeypatch.setattr(paddle_worker, "exclusive_paddle_worker", fake_lock)
    monkeypatch.setattr(paddle_worker, "prepared_transaction_ids", lambda *a, **k: [])
    monkeypatch.setattr(
        paddle_worker, "NitrosendLicenseClient",
        lambda *a, **k: pytest.fail("Sender should not be constructed without deliveries"),
    )
    response = http.post("/v1/internal/paddle-worker/deliver", headers={
        "X-Worker-Token": cfg.paddle_worker_http_secret
    })
    assert response.status_code == 200
    assert response.json() == {"status": "delivered", "ready": 0, "sent": 0}


def test_deliver_dispatches_only_eligible_prepared_licenses(client, monkeypatch):
    from contextlib import contextmanager
    from app.api import paddle_worker

    http, cfg = client
    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(update={
        "paddle_worker_http_delivery_enabled": True,
        "email_delivery": "nitrosend",
        "nitrosend_api_key": "nitrosend_test_key",
        "nitrosend_from": "hello@example.com",
    })

    @contextmanager
    def fake_lock():
        yield True

    calls = []
    monkeypatch.setattr(paddle_worker, "exclusive_paddle_worker", fake_lock)
    monkeypatch.setattr(paddle_worker, "prepared_transaction_ids", lambda *a, **k: ["txn_test"])
    monkeypatch.setattr(paddle_worker, "PaddleVerificationClient", lambda *a: "verifier")
    monkeypatch.setattr(paddle_worker, "NitrosendLicenseClient", lambda *a: "sender")
    def dispatch(db, settings, verifier, sender):
        calls.append((verifier, sender))
        return 1
    monkeypatch.setattr(paddle_worker, "dispatch_prepared_deliveries", dispatch)
    response = http.post("/v1/internal/paddle-worker/deliver", headers={
        "X-Worker-Token": cfg.paddle_worker_http_secret
    })
    assert response.status_code == 200
    assert response.json() == {"status": "delivered", "ready": 1, "sent": 1}
    assert calls == [("verifier", "sender")]


def test_live_worker_rejected_until_separate_processing_opt_in(client):
    http, cfg = client
    live = cfg.model_copy(update={
        "environment": "production",
        "licensing_provider": "paddle",
        "paddle_sandbox": False,
        "paddle_worker_http_execute_enabled": True,
        "paddle_live_processing_enabled": False,
    })
    app.dependency_overrides[get_settings] = lambda: live
    response = http.post("/v1/internal/paddle-worker/execute", headers={
        "X-Worker-Token": cfg.paddle_worker_http_secret,
    })
    assert response.status_code == 503
    assert response.json()["detail"] == "Paddle worker unavailable"


def test_live_delivery_rejected_until_separate_processing_opt_in(client):
    http, cfg = client
    live = cfg.model_copy(update={
        "environment": "production",
        "licensing_provider": "paddle",
        "paddle_sandbox": False,
        "paddle_worker_http_delivery_enabled": True,
        "paddle_live_processing_enabled": False,
    })
    app.dependency_overrides[get_settings] = lambda: live
    response = http.post("/v1/internal/paddle-worker/deliver", headers={
        "X-Worker-Token": cfg.paddle_worker_http_secret,
    })
    assert response.status_code == 503
    assert response.json()["detail"] == "Paddle worker unavailable"


def test_adjustments_worker_requires_token_and_separate_opt_in(client):
    http, cfg = client
    path = "/v1/internal/paddle-worker/adjustments"
    assert http.post(path).status_code == 401
    assert http.post(path, headers={"X-Worker-Token": "wrong"}).status_code == 401
    assert http.post(path, headers={
        "X-Worker-Token": cfg.paddle_worker_http_secret,
    }).status_code == 503


def test_adjustments_worker_executes_only_verified_refunds(client, monkeypatch):
    from contextlib import contextmanager
    from app.api import paddle_worker

    http, cfg = client
    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(update={
        "paddle_worker_http_adjustments_enabled": True,
    })

    @contextmanager
    def fake_lock():
        yield True

    calls = []
    monkeypatch.setattr(paddle_worker, "exclusive_paddle_worker", fake_lock)
    monkeypatch.setattr(paddle_worker, "PaddleVerificationClient", lambda *a: "verifier")
    def fake_process(db, settings, verifier):
        calls.append(verifier)
        return 2
    monkeypatch.setattr(paddle_worker, "process_queued_paddle_adjustments", fake_process)
    response = http.post("/v1/internal/paddle-worker/adjustments", headers={
        "X-Worker-Token": cfg.paddle_worker_http_secret,
    })
    assert response.status_code == 200
    assert response.json() == {"status": "processed", "processed": 2}
    assert calls == ["verifier"]


def test_adjustments_worker_busy_does_not_process(client, monkeypatch):
    from contextlib import contextmanager
    from app.api import paddle_worker

    http, cfg = client
    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(update={
        "paddle_worker_http_adjustments_enabled": True,
    })
    @contextmanager
    def busy_lock():
        yield False
    monkeypatch.setattr(paddle_worker, "exclusive_paddle_worker", busy_lock)
    monkeypatch.setattr(paddle_worker, "process_queued_paddle_adjustments",
                        lambda *a: pytest.fail("Busy adjustment worker must not run"))
    response = http.post("/v1/internal/paddle-worker/adjustments", headers={
        "X-Worker-Token": cfg.paddle_worker_http_secret,
    })
    assert response.status_code == 200
    assert response.json() == {"status": "busy", "processed": 0}


def test_adjustments_worker_live_requires_opt_in(client):
    http, cfg = client
    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(update={
        "environment": "production",
        "licensing_provider": "paddle",
        "paddle_sandbox": False,
        "paddle_worker_http_adjustments_enabled": True,
        "paddle_live_processing_enabled": False,
    })
    response = http.post("/v1/internal/paddle-worker/adjustments", headers={
        "X-Worker-Token": cfg.paddle_worker_http_secret,
    })
    assert response.status_code == 503


def test_adjustment_preview_is_authenticated_and_read_only(client):
    http, cfg = client
    path = "/v1/internal/paddle-worker/adjustments/preview"
    assert http.post(path).status_code == 401
    assert http.post(path, headers={"X-Worker-Token": "wrong"}).status_code == 401
    response = http.post(path, headers={"X-Worker-Token": cfg.paddle_worker_http_secret})
    assert response.status_code == 200
    assert response.json() == {
        "status": "preview", "queued": 0, "review_required": 0, "processed": 0,
    }
    assert http.get(path).status_code == 405


def test_adjustment_preview_rejects_unsafe_environment(client):
    http, cfg = client
    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(update={
        "paddle_sandbox": False,
    })
    response = http.post("/v1/internal/paddle-worker/adjustments/preview", headers={
        "X-Worker-Token": cfg.paddle_worker_http_secret,
    })
    assert response.status_code == 503


def test_manual_reconciliation_requires_token_and_explicit_opt_in(client):
    http, cfg = client
    path = "/v1/internal/paddle-worker/adjustments/reconcile/evt_reviewed"
    assert http.post(path).status_code == 401
    assert http.post(path, headers={"X-Worker-Token": "bad"}).status_code == 401
    assert http.post(path, headers={
        "X-Worker-Token": cfg.paddle_worker_http_secret,
    }).status_code == 503


def test_manual_reconciliation_uses_lock_and_event_id(client, monkeypatch):
    from contextlib import contextmanager
    from app.api import paddle_worker

    http, cfg = client
    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(update={
        "paddle_worker_http_reconcile_enabled": True,
    })

    @contextmanager
    def acquired():
        yield True

    calls = []
    monkeypatch.setattr(paddle_worker, "exclusive_paddle_worker", acquired)
    monkeypatch.setattr(paddle_worker, "PaddleVerificationClient", lambda cfg: "verifier")
    def reconcile(db, settings, verifier, event_id):
        calls.append((verifier, event_id))
        return "REVIEW_REQUIRED"
    monkeypatch.setattr(paddle_worker, "reconcile_paddle_adjustment", reconcile)
    response = http.post(
        "/v1/internal/paddle-worker/adjustments/reconcile/evt_one_event",
        headers={"X-Worker-Token": cfg.paddle_worker_http_secret},
    )
    assert response.status_code == 200
    assert response.json() == {"status": "review_required"}
    assert calls == [("verifier", "evt_one_event")]


def test_manual_reconciliation_busy_never_calls_provider(client, monkeypatch):
    from contextlib import contextmanager
    from app.api import paddle_worker

    http, cfg = client
    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(update={
        "paddle_worker_http_reconcile_enabled": True,
    })

    @contextmanager
    def busy():
        yield False

    monkeypatch.setattr(paddle_worker, "exclusive_paddle_worker", busy)
    monkeypatch.setattr(paddle_worker, "PaddleVerificationClient",
        lambda *a: pytest.fail("Busy worker must not call provider"))
    response = http.post(
        "/v1/internal/paddle-worker/adjustments/reconcile/evt_one_event",
        headers={"X-Worker-Token": cfg.paddle_worker_http_secret},
    )
    assert response.status_code == 200
    assert response.json() == {"status": "busy"}


def test_manual_reconciliation_rejects_bad_id_and_unsafe_environment(client):
    http, cfg = client
    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(update={
        "paddle_worker_http_reconcile_enabled": True,
    })
    prefix = "/v1/internal/paddle-worker/adjustments/reconcile/"
    headers = {"X-Worker-Token": cfg.paddle_worker_http_secret}
    assert http.post(prefix + "wrong", headers=headers).status_code == 400
    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(update={
        "paddle_worker_http_reconcile_enabled": True,
        "paddle_sandbox": False,
    })
    assert http.post(prefix + "evt_one_event", headers=headers).status_code == 503


def test_live_adjustment_preview_read_only_while_workers_disabled(client, monkeypatch):
    from app.api import paddle_worker

    http, cfg = client
    live = cfg.model_copy(update={
        "environment": "production",
        "licensing_provider": "paddle",
        "paddle_sandbox": False,
        "database_url": "postgresql+psycopg://tester:example@ep-test.neon.tech/neondb",
        "paddle_live_database_host": "ep-test.neon.tech",
        "paddle_live_processing_enabled": False,
        "paddle_worker_http_execute_enabled": False,
        "paddle_worker_http_delivery_enabled": False,
        "paddle_worker_http_adjustments_enabled": False,
    })
    app.dependency_overrides[get_settings] = lambda: live
    calls = []
    monkeypatch.setattr(
        paddle_worker, "adjustment_queue_summary",
        lambda db: (calls.append("read") or {"queued": 3, "review_required": 1, "processed": 2}),
    )
    headers = {"X-Worker-Token": cfg.paddle_worker_http_secret}
    assert http.post("/v1/internal/paddle-worker/adjustments/preview").status_code == 401
    response = http.post("/v1/internal/paddle-worker/adjustments/preview", headers=headers)
    assert response.status_code == 200
    assert response.json() == {
        "status": "preview", "queued": 3, "review_required": 1, "processed": 2,
    }
    assert calls == ["read"]
    assert http.post("/v1/internal/paddle-worker/execute", headers=headers).status_code == 503
    assert http.post("/v1/internal/paddle-worker/adjustments", headers=headers).status_code == 503
    assert http.post("/v1/internal/paddle-worker/deliver", headers=headers).status_code == 503


@pytest.mark.parametrize("overrides", [
    {"database_url": "postgresql+psycopg://tester:example@localhost/neondb"},
    {"database_url": "postgresql+psycopg://tester:example@ep-test.neon.tech/kenjibalance_paddle_test"},
    {"licensing_provider": "lemonsqueezy"},
    {"paddle_sandbox": True},
])
def test_live_adjustment_preview_rejects_wrong_environment(client, overrides):
    http, cfg = client
    live = cfg.model_copy(update={
        "environment": "production",
        "licensing_provider": "paddle",
        "paddle_sandbox": False,
        "database_url": "postgresql+psycopg://tester:example@ep-test.neon.tech/neondb",
        "paddle_live_processing_enabled": False,
    }).model_copy(update=overrides)
    app.dependency_overrides[get_settings] = lambda: live
    response = http.post(
        "/v1/internal/paddle-worker/adjustments/preview",
        headers={"X-Worker-Token": cfg.paddle_worker_http_secret},
    )
    assert response.status_code == 503


def test_live_generic_database_preview_requires_matching_pinned_host(client, monkeypatch):
    from app.api import paddle_worker

    http, cfg = client
    configured = cfg.model_copy(update={
        "environment": "production",
        "licensing_provider": "paddle",
        "paddle_sandbox": False,
        "database_url": "postgresql+psycopg://user:password@ep-live-unique.neon.tech/neondb",
        "paddle_live_database_name": "neondb",
        "paddle_live_database_host": "ep-live-unique.neon.tech",
        "paddle_live_processing_enabled": False,
    })
    app.dependency_overrides[get_settings] = lambda: configured
    monkeypatch.setattr(paddle_worker, "adjustment_queue_summary", lambda db: {
        "queued": 0, "review_required": 0, "processed": 0,
    })
    headers = {"X-Worker-Token": cfg.paddle_worker_http_secret}
    path = "/v1/internal/paddle-worker/adjustments/preview"
    assert http.post(path, headers=headers).status_code == 200
    assert http.post("/v1/internal/paddle-worker/execute", headers=headers).status_code == 503
    assert http.post("/v1/internal/paddle-worker/deliver", headers=headers).status_code == 503
    assert http.post("/v1/internal/paddle-worker/adjustments", headers=headers).status_code == 503

    for overrides in (
        {"paddle_live_database_host": None},
        {"paddle_live_database_host": "ep-other.neon.tech"},
        {"paddle_live_database_name": "other_database"},
        {"database_url": "postgresql+psycopg://user:password@ep-sandbox.neon.tech/neondb"},
    ):
        app.dependency_overrides[get_settings] = lambda overrides=overrides: configured.model_copy(update=overrides)
        assert http.post(path, headers=headers).status_code == 503
