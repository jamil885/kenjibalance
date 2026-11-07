import pytest
from fastapi.testclient import TestClient

from app.api import nitrosend_test
from app.config import get_settings
from app.main import app


TEST_TOKEN = "nitrosend-test-token-for-tests-only-000000"


@pytest.fixture
def client(settings, monkeypatch):
    monkeypatch.setattr(nitrosend_test, "_send_attempted", False)
    cfg = settings.model_copy(update={
        "environment": "production",
        "email_delivery": "nitrosend",
        "nitrosend_api_key": "fake-nitrosend-key",
        "nitrosend_from": "hello@kenjinexa-de7853f6.nitrosend.net",
        "nitrosend_test_endpoint_enabled": True,
        "nitrosend_test_http_secret": TEST_TOKEN,
    })
    app.dependency_overrides[get_settings] = lambda: cfg
    try:
        with TestClient(app) as http:
            yield http, cfg
    finally:
        app.dependency_overrides.clear()


def test_test_send_requires_dedicated_token(client):
    http, _ = client
    path = "/v1/internal/nitrosend-test/send"
    assert http.post(path).status_code == 401
    assert http.post(path, headers={"X-Nitrosend-Test-Token": "wrong"}).status_code == 401


def test_test_send_is_disabled_by_default(client):
    http, cfg = client
    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(update={
        "nitrosend_test_endpoint_enabled": False,
    })
    response = http.post("/v1/internal/nitrosend-test/send", headers={
        "X-Nitrosend-Test-Token": TEST_TOKEN,
    })
    assert response.status_code == 404


def test_test_send_refuses_nonproduction_and_wrong_sender(client):
    http, cfg = client
    path = "/v1/internal/nitrosend-test/send"
    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(update={
        "environment": "test",
    })
    assert http.post(path, headers={"X-Nitrosend-Test-Token": TEST_TOKEN}).status_code == 404

    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(update={
        "nitrosend_from": "unexpected@example.com",
    })
    assert http.post(path, headers={"X-Nitrosend-Test-Token": TEST_TOKEN}).status_code == 503


def test_test_send_uses_only_fixed_authorized_recipient_and_is_one_shot(
    client, monkeypatch
):
    http, _ = client
    calls = []

    class FakeNitrosendClient:
        def __init__(self, api_key):
            assert api_key == "fake-nitrosend-key"

        def send(self, *, payload, delivery_id):
            calls.append((payload, delivery_id))
            return "mock-message-123"

    monkeypatch.setattr(nitrosend_test, "NitrosendLicenseClient", FakeNitrosendClient)
    path = "/v1/internal/nitrosend-test/send"
    headers = {"X-Nitrosend-Test-Token": TEST_TOKEN}
    response = http.post(path, headers=headers, json={
        "to": "attacker@example.com",
        "license_key": "should-never-be-used",
    })

    assert response.status_code == 200
    assert response.json() == {
        "status": "accepted",
        "recipient": "dixonjamil3@gmail.com",
        "message_id": "mock-message-123",
    }
    assert len(calls) == 1
    payload, delivery_id = calls[0]
    assert payload["to"] == "dixonjamil3@gmail.com"
    assert payload["from"] == "hello@kenjinexa-de7853f6.nitrosend.net"
    assert "licencia" in payload["body"].lower()
    assert "license_key" not in payload
    assert delivery_id == "manual-test-20261107-dixonjamil3"

    again = http.post(path, headers=headers)
    assert again.status_code == 409
    assert len(calls) == 1


def test_test_send_does_not_attempt_when_provider_is_not_nitrosend(client):
    http, cfg = client
    app.dependency_overrides[get_settings] = lambda: cfg.model_copy(update={
        "email_delivery": "resend",
    })
    response = http.post("/v1/internal/nitrosend-test/send", headers={
        "X-Nitrosend-Test-Token": TEST_TOKEN,
    })
    assert response.status_code == 503
    assert nitrosend_test._send_attempted is False


def test_test_send_provider_failure_consumes_one_shot(client, monkeypatch):
    http, _ = client

    class FailingNitrosendClient:
        def __init__(self, api_key):
            pass

        def send(self, *, payload, delivery_id):
            import httpx
            raise httpx.ConnectError("simulated")

    monkeypatch.setattr(nitrosend_test, "NitrosendLicenseClient", FailingNitrosendClient)
    response = http.post("/v1/internal/nitrosend-test/send", headers={
        "X-Nitrosend-Test-Token": TEST_TOKEN,
    })
    assert response.status_code == 502
    assert nitrosend_test._send_attempted is True
