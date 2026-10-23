import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.db.session import get_db
from app.main import app


@pytest.fixture
def client(db, settings):
    cfg = settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "paddle_cloud_worker_enabled": True,
        "paddle_api_key": "pdl_sdbx_apikey_example",
        "database_url": "postgresql+psycopg://user:password@ep-example.aws.neon.tech/kenjibalance_paddle_test",
        "paddle_worker_http_secret": "test-scheduler-token-strong-00000000000",
    })
    app.dependency_overrides[get_settings] = lambda: cfg
    def override_db():
        yield db
    app.dependency_overrides[get_db] = override_db
    try:
        yield TestClient(app), cfg
    finally:
        app.dependency_overrides.clear()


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
