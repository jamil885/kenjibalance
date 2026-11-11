import httpx
import pytest

from app.services.nitrosend_license import NitrosendLicenseClient, nitrosend_license_payload


def test_license_message_structure_and_secret_escaping():
    payload = nitrosend_license_payload(
        sender="hello@kenjinexa.nitrosend.net",
        recipient="buyer@example.com",
        license_key="KB-" + "x" * 32 + "<script>",
    )
    assert payload["channel"] == "email"
    assert payload["from"] == "hello@kenjinexa.nitrosend.net"
    assert payload["to"] == "buyer@example.com"
    assert "2 dispositivos" in payload["body"]
    assert "Descargar KenjiBalance" in payload["body"]
    assert "kenjinexa.kesug.com/kenjibalance.html" in payload["body"]
    assert "github.com/jamil885/kenjibalance/releases/latest" in payload["body"]
    assert "Windows" in payload["body"] and "Ubuntu/Linux" in payload["body"]
    assert "activación" in payload["body"].lower()
    assert "<script>" not in payload["html"]


def test_send_uses_required_idempotency_header():
    requests = []

    def mock(request):
        requests.append(request)
        return httpx.Response(201, json={"id": 48213})

    client = NitrosendLicenseClient(
        "fake-test-key",
        httpx.Client(transport=httpx.MockTransport(mock)),
    )
    msg = client.send(payload={"channel": "email"}, delivery_id="delivery-abc")
    assert msg == "48213"
    assert requests[0].url.path == "/v1/my/messages"
    assert requests[0].headers["Idempotency-Key"] == "kenjibalance-license-delivery-abc"
    assert requests[0].headers["Authorization"] == "Bearer fake-test-key"


def test_send_rejects_unknown_response():
    client = NitrosendLicenseClient(
        "fake-test-key",
        httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(201, json={})
        )),
    )
    with pytest.raises(ValueError, match="message ID"):
        client.send(payload={}, delivery_id="a")


def test_send_http_error_propagates():
    client = NitrosendLicenseClient(
        "fake-test-key",
        httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(429, json={"code": "rate_limited"})
        )),
    )
    with pytest.raises(httpx.HTTPStatusError):
        client.send(payload={}, delivery_id="a")


def test_invalid_key_never_sent():
    with pytest.raises(ValueError):
        nitrosend_license_payload(
            sender="hello@kenjinexa.nitrosend.net",
            recipient="buyer@example.com",
            license_key="BAD",
        )
