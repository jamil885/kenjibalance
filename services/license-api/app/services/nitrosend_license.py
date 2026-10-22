"""Nitrosend transactional delivery for KenjiBalance.

No message is dispatched on import. Calling send() requires explicit orchestration.
"""
from html import escape

import httpx


def nitrosend_license_payload(*, sender: str, recipient: str, license_key: str) -> dict:
    if not license_key.startswith("KB-") or len(license_key) < 20:
        raise ValueError("invalid KenjiBalance license key")
    if not sender.strip() or not recipient.strip():
        raise ValueError("sender and recipient are required")
    key_html = escape(license_key)
    return {
        "channel": "email",
        "from": sender,
        "to": recipient,
        "subject": "Tu licencia de KenjiBalance — 2 dispositivos",
        "html": (
            "<h2>¡Gracias por comprar KenjiBalance!</h2>"
            "<p>Tu licencia de pago único incluye dos dispositivos.</p>"
            f"<p><strong>Clave:</strong> <code>{key_html}</code></p>"
            "<p>Abre KenjiBalance, elige activar licencia e introduce la clave "
            "y el correo utilizado durante tu compra.</p>"
            "<p>Guarda este mensaje en un lugar seguro.</p>"
        ),
        "body": (
            "Gracias por comprar KenjiBalance. Tu licencia de pago único "
            "incluye 2 dispositivos.\n"
            f"Clave: {license_key}\n"
            "Abre KenjiBalance y activa tu licencia con esta clave "
            "y el correo de compra."
        ),
    }


class NitrosendLicenseClient:
    def __init__(self, api_key: str, client: httpx.Client | None = None):
        if not api_key:
            raise ValueError("Nitrosend API key is required")
        self.api_key = api_key
        self.client = client or httpx.Client(timeout=15.0)

    def send(self, *, payload: dict, delivery_id: str) -> str:
        if not delivery_id or len(delivery_id) > 110:
            raise ValueError("invalid delivery ID")
        response = self.client.post(
            "https://api.nitrosend.com/v1/my/messages",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Idempotency-Key": f"kenjibalance-license-{delivery_id}",
                "Content-Type": "application/json",
            },
            json=payload,
        )
        response.raise_for_status()
        data = response.json()
        message = data.get("data", data) if isinstance(data, dict) else None
        message_id = message.get("id") if isinstance(message, dict) else None
        if isinstance(message_id, bool) or not isinstance(message_id, (str, int)):
            raise ValueError("Nitrosend response missing message ID")
        return str(message_id)
