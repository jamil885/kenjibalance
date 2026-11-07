"""KenjiBalance purchase email template and isolated Resend HTTP adapter.

This module is not connected to webhooks or background jobs. A separate
delivery coordinator must authorize any real send and update durable status.
"""
from html import escape

import httpx


def license_email_payload(*, sender: str, recipient: str, license_key: str) -> dict:
    if not license_key.startswith("KB-") or len(license_key) < 20:
        raise ValueError("invalid KenjiBalance license key")
    if not sender.strip() or not recipient.strip():
        raise ValueError("sender and recipient are required")
    safe_key = escape(license_key)
    return {
        "from": sender,
        "to": [recipient],
        "subject": "Tu licencia de KenjiBalance — 2 dispositivos",
        "html": (
            "<h2>¡Gracias por comprar KenjiBalance!</h2>"
            "<p>Tu licencia de pago único incluye dos dispositivos.</p>"
            f"<p><strong>Clave:</strong> <code>{safe_key}</code></p>"
            "<p>Abre KenjiBalance y selecciona la opción para activar tu licencia. "
            "Introduce esta clave y el correo usado en tu compra.</p>"
            "<p>Conserva este mensaje en un lugar seguro y no compartas la clave.</p>"
        ),
    }


class ResendLicenseClient:
    def __init__(self, api_key: str, client: httpx.Client | None = None):
        if not api_key:
            raise ValueError("Resend API key is required")
        self.api_key = api_key
        self.client = client or httpx.Client(timeout=15)

    def send(self, *, payload: dict, delivery_id: str) -> str:
        """Send once per idempotency key within Resend's 24-hour window.

        Do not call until delivery state has been coordinated in PostgreSQL.
        """
        if not delivery_id or len(delivery_id) > 128:
            raise ValueError("delivery id is required")
        response = self.client.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Idempotency-Key": f"kenjibalance-license/{delivery_id}",
            },
            json=payload,
        )
        response.raise_for_status()
        data = response.json()
        message_id = data.get("id") if isinstance(data, dict) else None
        if not isinstance(message_id, str) or not message_id:
            raise ValueError("Resend response has no message ID")
        return message_id
