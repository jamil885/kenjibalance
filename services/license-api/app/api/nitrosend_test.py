"""Temporary, single-recipient Nitrosend smoke test; disabled by default."""

import hmac
import threading

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException

from app.config import Settings, get_settings
from app.services.nitrosend_license import NitrosendLicenseClient


router = APIRouter(
    prefix="/v1/internal/nitrosend-test",
    tags=["internal"],
    include_in_schema=False,
)

_TEST_RECIPIENT = "dixonjamil3@gmail.com"
_TEST_SENDER = "hello@kenjinexa-de7853f6.nitrosend.net"
_TEST_DELIVERY_ID = "manual-test-20261107-dixonjamil3"
_attempt_lock = threading.Lock()
_send_attempted = False


@router.post("/send")
def send_single_nitrosend_test(
    settings: Settings = Depends(get_settings),  # noqa: B008
    x_nitrosend_test_token: str | None = Header(
        default=None, alias="X-Nitrosend-Test-Token"
    ),
) -> dict[str, str]:
    """Send one fixed, non-license test message to the pre-authorized mailbox."""
    if not settings.nitrosend_test_endpoint_enabled or settings.environment != "production":
        raise HTTPException(status_code=404, detail="not found")

    configured = settings.nitrosend_test_http_secret
    if not configured:
        raise HTTPException(status_code=503, detail="test mail unavailable")
    if not x_nitrosend_test_token or not hmac.compare_digest(
        x_nitrosend_test_token, configured
    ):
        raise HTTPException(status_code=401, detail="unauthorized")

    if (
        settings.email_delivery != "nitrosend"
        or not settings.nitrosend_api_key
        or settings.nitrosend_from != _TEST_SENDER
    ):
        raise HTTPException(status_code=503, detail="test mail unavailable")

    global _send_attempted
    with _attempt_lock:
        if _send_attempted:
            raise HTTPException(status_code=409, detail="test send already attempted")
        # Fail closed: even a provider/network error consumes this one-shot endpoint.
        _send_attempted = True

    payload = {
        "channel": "email",
        "from": _TEST_SENDER,
        "to": _TEST_RECIPIENT,
        "subject": "Prueba técnica de correo — KenjiBalance",
        "html": (
            "<h2>Prueba técnica de correo</h2>"
            "<p>Este mensaje confirma la conexión de envío de KenjiBalance.</p>"
            "<p>No corresponde a una compra y no contiene ninguna licencia.</p>"
        ),
        "body": (
            "Prueba técnica de correo — KenjiBalance.\n"
            "Este mensaje confirma la conexión de envío.\n"
            "No corresponde a una compra y no contiene ninguna licencia."
        ),
    }

    try:
        message_id = NitrosendLicenseClient(settings.nitrosend_api_key).send(
            payload=payload,
            delivery_id=_TEST_DELIVERY_ID,
        )
    except (httpx.HTTPError, ValueError):
        raise HTTPException(status_code=502, detail="Nitrosend test send failed") from None

    return {
        "status": "accepted",
        "recipient": _TEST_RECIPIENT,
        "message_id": message_id,
    }
