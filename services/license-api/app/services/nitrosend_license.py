"""Nitrosend transactional delivery for KenjiBalance.

No message is dispatched on import. Calling send() requires explicit orchestration.
"""
from html import escape

import httpx


PRODUCT_URL = "https://kenjinexa.kesug.com/kenjibalance.html"
DOWNLOAD_URL = "https://github.com/jamil885/kenjibalance/releases/latest"


def nitrosend_license_payload(*, sender: str, recipient: str, license_key: str) -> dict:
    if not license_key.startswith("KB-") or len(license_key) < 20:
        raise ValueError("invalid KenjiBalance license key")
    if not sender.strip() or not recipient.strip():
        raise ValueError("sender and recipient are required")
    key_html = escape(license_key)
    recipient_html = escape(recipient)
    return {
        "channel": "email",
        "from": sender,
        "to": recipient,
        "subject": "Tu licencia de KenjiBalance está lista",
        "html": (
            "<h2>Tu licencia de KenjiBalance está lista</h2>"
            "<p>Se ha asignado a tu cuenta una licencia completa de KenjiBalance.</p>"
            "<p>Es una licencia de pago único que permite activar hasta dos dispositivos.</p>"
            f"<p><strong>Clave de licencia:</strong><br><code>{key_html}</code></p>"
            f"<p><strong>Correo asociado:</strong> {recipient_html}</p>"
            "<h3>1. Descarga e instalación</h3>"
            f'<p><a href="{DOWNLOAD_URL}">Descargar KenjiBalance para Windows o Ubuntu/Linux</a>.</p>'
            "<p>En Windows, descarga y ejecuta el instalador .exe. "
            "En Ubuntu, utiliza el paquete .deb o AppImage disponible en la publicación.</p>"
            "<h3>2. Activación</h3>"
            "<ol>"
            "<li>Abre KenjiBalance.</li>"
            "<li>En la pantalla de activación, introduce la clave indicada arriba.</li>"
            f"<li>Utiliza este mismo correo: <strong>{recipient_html}</strong>.</li>"
            "<li>Confirma la activación y espera el mensaje de éxito.</li>"
            "</ol>"
            f'<p>Consulta la <a href="{PRODUCT_URL}">guía del producto, instalación y activación</a>.</p>'
            "<p>Conserva este correo en un lugar seguro. No compartas tu clave de licencia.</p>"
            "<p>— Equipo KenjiNexa</p>"
        ),
        "body": (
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
