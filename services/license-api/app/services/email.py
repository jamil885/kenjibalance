import logging
from typing import Protocol

import httpx

from app.config import Settings


logger = logging.getLogger(__name__)


class EmailSender(Protocol):
    def send_trial_code(self, recipient: str, code: str) -> None: ...
    def send_license_management_code(self, recipient: str, code: str) -> None: ...


class ConsoleEmailSender:
    def send_trial_code(self, recipient: str, code: str) -> None:
        logger.warning("DEV ONLY - KenjiBalance trial code for %s: %s", recipient, code)

    def send_license_management_code(self, recipient: str, code: str) -> None:
        logger.warning("DEV ONLY - KenjiBalance license management code for %s: %s", recipient, code)


class DisabledEmailSender:
    def send_trial_code(self, recipient: str, code: str) -> None:
        raise RuntimeError("email delivery is disabled")

    def send_license_management_code(self, recipient: str, code: str) -> None:
        raise RuntimeError("email delivery is disabled")


class ResendEmailSender:
    def __init__(self, api_key: str, sender: str) -> None:
        self.api_key = api_key
        self.sender = sender

    def send_trial_code(self, recipient: str, code: str) -> None:
        response = httpx.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "from": self.sender,
                "to": [recipient],
                "subject": f"{code} es tu código de KenjiBalance",
                "html": (
                    "<p>Tu código para iniciar o recuperar la prueba de KenjiBalance es:</p>"
                    f"<p style=\"font-size:28px;font-weight:700;letter-spacing:4px\">{code}</p>"
                    "<p>El código expira en 10 minutos. Si no lo solicitaste, ignora este correo.</p>"
                ),
            },
            timeout=10.0,
        )
        response.raise_for_status()

    def send_license_management_code(self, recipient: str, code: str) -> None:
        response = httpx.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            json={
                "from": self.sender,
                "to": [recipient],
                "subject": f"{code} es tu código para administrar KenjiBalance",
                "html": (
                    "<p>Solicitaste administrar los dispositivos de tu licencia KenjiBalance.</p>"
                    f"<p style=\"font-size:28px;font-weight:700;letter-spacing:4px\">{code}</p>"
                    "<p>El código expira en 10 minutos. No lo compartas con nadie.</p>"
                ),
            },
            timeout=10.0,
        )
        response.raise_for_status()


def build_email_sender(settings: Settings) -> EmailSender:
    if settings.email_delivery == "console":
        if settings.environment == "production":
            raise RuntimeError("console email delivery cannot run in production")
        return ConsoleEmailSender()
    if settings.email_delivery == "resend":
        if not settings.resend_api_key or not settings.email_from:
            raise RuntimeError("Resend email delivery is not fully configured")
        return ResendEmailSender(settings.resend_api_key, settings.email_from)
    return DisabledEmailSender()
