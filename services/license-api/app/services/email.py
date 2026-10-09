import logging
from typing import Protocol

from app.config import Settings


logger = logging.getLogger(__name__)


class EmailSender(Protocol):
    def send_trial_code(self, recipient: str, code: str) -> None: ...


class ConsoleEmailSender:
    def send_trial_code(self, recipient: str, code: str) -> None:
        logger.warning("DEV ONLY - KenjiBalance trial code for %s: %s", recipient, code)


class DisabledEmailSender:
    def send_trial_code(self, recipient: str, code: str) -> None:
        raise RuntimeError("email delivery is disabled")


def build_email_sender(settings: Settings) -> EmailSender:
    if settings.email_delivery == "console":
        if settings.environment == "production":
            raise RuntimeError("console email delivery cannot run in production")
        return ConsoleEmailSender()
    return DisabledEmailSender()
