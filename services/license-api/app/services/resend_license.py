"""KenjiBalance license delivery email template and isolated Resend HTTP adapter.

This module is not connected to webhooks or background jobs. A separate
delivery coordinator must authorize any real send and update durable status.
"""
from html import escape

import httpx


PRODUCT_URL = "https://kenjinexa.kesug.com/kenjibalance.html"
DOWNLOAD_URL = "https://github.com/jamil885/kenjibalance/releases/latest"


def license_email_payload(*, sender: str, recipient: str, license_key: str) -> dict:
    if not license_key.startswith("KB-") or len(license_key) < 20:
        raise ValueError("invalid KenjiBalance license key")
    if not sender.strip() or not recipient.strip():
        raise ValueError("sender and recipient are required")
    safe_key = escape(license_key)
    safe_recipient = escape(recipient)
    return {
        "from": sender,
        "to": [recipient],
        "subject": "Tu licencia de KenjiBalance está lista",
        "html": (
            "<h2>Tu licencia de KenjiBalance está lista</h2>"
            "<p>Se ha asignado a tu cuenta una licencia completa de KenjiBalance.</p>"
            "<p>Es una licencia de pago único que permite activar hasta dos dispositivos.</p>"
            f"<p><strong>Clave de licencia:</strong><br><code>{safe_key}</code></p>"
            f"<p><strong>Correo asociado:</strong> {safe_recipient}</p>"
            "<h3>1. Descarga e instalación</h3>"
            f'<p><a href="{DOWNLOAD_URL}">Descargar KenjiBalance para Windows o Ubuntu/Linux</a>.</p>'
            "<p>En Windows, descarga y ejecuta el instalador .exe. "
            "En Ubuntu, utiliza el paquete .deb o AppImage disponible en la publicación.</p>"
            "<h3>2. Activación</h3>"
            "<ol>"
            "<li>Abre KenjiBalance.</li>"
            "<li>En la pantalla de activación, introduce la clave indicada arriba.</li>"
            f"<li>Utiliza este mismo correo: <strong>{safe_recipient}</strong>.</li>"
            "<li>Confirma la activación y espera el mensaje de éxito.</li>"
            "</ol>"
            f'<p>Consulta la <a href="{PRODUCT_URL}">guía del producto, instalación y activación</a>.</p>'
            "<p>Conserva este correo en un lugar seguro. No compartas tu clave de licencia.</p>"
            "<p>— Equipo KenjiNexa</p>"
        ),
        "text": (
            "Tu licencia de KenjiBalance está lista.\n\n"
            "Se ha asignado a tu cuenta una licencia completa de pago único, "
            "válida para hasta dos dispositivos.\n\n"
            f"Clave de licencia: {license_key}\n"
            f"Correo asociado: {recipient}\n\n"
            "DESCARGA E INSTALACIÓN\n"
            f"{DOWNLOAD_URL}\n"
            "Windows: descarga y ejecuta el instalador .exe. "
            "Ubuntu/Linux: utiliza el paquete .deb o AppImage disponible en la publicación.\n\n"
            "ACTIVACIÓN\n"
            "1. Abre KenjiBalance.\n"
            "2. Introduce la clave de licencia indicada en este correo.\n"
            f"3. Utiliza el mismo correo: {recipient}.\n"
            "4. Confirma la activación y espera el mensaje de éxito.\n\n"
            f"Guía del producto, instalación y activación: {PRODUCT_URL}\n\n"
            "Conserva este correo en un lugar seguro y no compartas tu clave.\n"
            "— Equipo KenjiNexa"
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
