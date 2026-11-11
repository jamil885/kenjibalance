import httpx
import pytest

from app.services.resend_license import ResendLicenseClient, license_email_payload


def test_email_template_has_license_and_device_limit():
    payload = license_email_payload(
        sender="KenjiBalance <licencias@example.com>",
        recipient="buyer@example.com",
        license_key="KB-abcdefghijklmnopqrstuvwxyz1234567890",
    )
    assert payload["to"] == ["buyer@example.com"]
    assert "dos dispositivos" in payload["html"]
    assert "KB-abcdefghijklmnopqrstuvwxyz1234567890" in payload["html"]
    assert "kenjinexa.kesug.com/kenjibalance.html" in payload["text"]
    assert "github.com/jamil885/kenjibalance/releases/latest" in payload["text"]
    assert "Windows" in payload["text"] and "Ubuntu/Linux" in payload["text"]
    assert "activación" in payload["text"].lower()


def test_email_template_escapes_user_input():
    payload = license_email_payload(
        sender="licencias@example.com",
        recipient="buyer@example.com",
        license_key="KB-" + "x" * 32 + "<script>",
    )
    assert "<script>" not in payload["html"]


def test_resend_client_uses_idempotency_header_without_real_network():
    seen = []

    def mock(request):
        seen.append(request)
        return httpx.Response(200, json={"id": "email_mock_123"})

    http = httpx.Client(transport=httpx.MockTransport(mock))
    adapter = ResendLicenseClient("fake-key", http)
    payload = license_email_payload(
        sender="licencias@example.com",
        recipient="buyer@example.com",
        license_key="KB-" + "x" * 32,
    )
    result = adapter.send(payload=payload, delivery_id="delivery-123")
    assert result == "email_mock_123"
    assert seen[0].headers["Idempotency-Key"] == "kenjibalance-license/delivery-123"
    assert seen[0].headers["Authorization"] == "Bearer fake-key"


def test_resend_send_error_does_not_look_successful():
    http = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(503)
    ))
    with pytest.raises(httpx.HTTPStatusError):
        ResendLicenseClient("fake-key", http).send(
            payload={"from": "sender@example.com", "to": ["buyer@example.com"]},
            delivery_id="delivery-123",
        )


def test_resend_missing_message_id_rejected():
    http = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={})
    ))
    with pytest.raises(ValueError, match="message ID"):
        ResendLicenseClient("fake-key", http).send(
            payload={"from": "sender@example.com", "to": ["buyer@example.com"]},
            delivery_id="delivery-123",
        )
