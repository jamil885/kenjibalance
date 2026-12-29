from fastapi.testclient import TestClient

from app.config import get_settings
from app.main import app
from app.services.paddle_checkout import PaddleCheckoutClient


def test_paddle_checkout_endpoint_never_falls_back_to_lemonsqueezy(settings):
    cfg = settings.model_copy(update={"licensing_provider": "lemonsqueezy"})
    app.dependency_overrides[get_settings] = lambda: cfg
    try:
        response = TestClient(app).post("/v1/licenses/paddle-checkout", json={})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 503
    assert response.json()["detail"] == "Paddle checkout is not configured"


def test_paddle_checkout_endpoint_returns_paddle_url(settings, monkeypatch):
    cfg = settings.model_copy(update={
        "environment": "development",
        "licensing_provider": "paddle",
        "paddle_sandbox": True,
        "paddle_checkout_enabled": True,
        "paddle_api_key": "pdl_sdbx_apikey_test_only",
        "paddle_checkout_allowed_host": "checkout.example.com",
    })
    monkeypatch.setattr(PaddleCheckoutClient, "base_checkout", lambda self: "https://checkout.paddle.com/pay")
    app.dependency_overrides[get_settings] = lambda: cfg
    try:
        response = TestClient(app).post("/v1/licenses/paddle-checkout", json={})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json() == {
        "status": "CHECKOUT_READY",
        "checkout_url": "https://checkout.paddle.com/pay",
    }


def test_paddle_checkout_endpoint_rejects_disabled_checkout(settings):
    cfg = settings.model_copy(update={
        "environment": "development",
        "licensing_provider": "paddle",
        "paddle_checkout_enabled": False,
    })
    app.dependency_overrides[get_settings] = lambda: cfg
    try:
        response = TestClient(app).post("/v1/licenses/paddle-checkout", json={})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 503
    assert response.json()["detail"] == "Paddle checkout is disabled"


def test_cors_allows_only_kenjinexa_origin():
    client = TestClient(app)
    response = client.options(
        "/v1/licenses/paddle-checkout",
        headers={
            "Origin": "https://kenjinexa.kesug.com",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "https://kenjinexa.kesug.com"
