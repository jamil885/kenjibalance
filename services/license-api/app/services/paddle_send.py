"""Explicit Sandbox license delivery coordinator.

Not connected to a webhook or scheduler. Sending is explicitly opt-in and
uncertain network outcomes require manual review; never blindly resend.
"""
import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.services.paddle_environment import require_paddle_purchase_environment
from app.models.license import License
from app.models.license_delivery import LicenseDelivery
from app.security.hashing import email_hash, license_key_hash
from app.services.license_crypto import LicenseKeyCipher
from app.services.paddle_delivery import prepare_paddle_license_delivery
from app.services.paddle_verification import PaddleVerificationClient
from app.services.resend_license import ResendLicenseClient, license_email_payload
from app.services.nitrosend_license import NitrosendLicenseClient, nitrosend_license_payload


logger = logging.getLogger(__name__)

STALE_PADDLE_DELIVERY_MINUTES = 15
STALE_PADDLE_DELIVERY_BATCH_SIZE = 100


def review_stale_paddle_deliveries(
    db: Session,
    *,
    now: datetime | None = None,
    stale_after_minutes: int = STALE_PADDLE_DELIVERY_MINUTES,
    limit: int = STALE_PADDLE_DELIVERY_BATCH_SIZE,
) -> int:
    """Move abandoned SENDING reservations to manual review, never retry them."""
    if stale_after_minutes < 1 or not 1 <= limit <= 500:
        raise ValueError("invalid stale delivery review limits")
    current_time = now or datetime.now(UTC)
    cutoff = current_time - timedelta(minutes=stale_after_minutes)
    rows = list(db.scalars(
        select(LicenseDelivery)
        .where(
            LicenseDelivery.status == "SENDING",
            LicenseDelivery.sending_started_at.is_not(None),
            LicenseDelivery.sending_started_at <= cutoff,
        )
        .order_by(LicenseDelivery.sending_started_at.asc())
        .limit(limit)
        .with_for_update(skip_locked=True)
    ))
    if not rows:
        return 0
    for row in rows:
        row.status = "REVIEW_REQUIRED"
    db.commit()
    logger.warning(
        "Moved %s stale Paddle email deliveries to REVIEW_REQUIRED; no automatic retry",
        len(rows),
    )
    return len(rows)


def send_prepared_paddle_license(
    db: Session,
    settings: Settings,
    verifier: PaddleVerificationClient,
    resend: ResendLicenseClient | NitrosendLicenseClient,
    transaction_id: str,
) -> tuple[str, bool]:
    """Send a previously prepared license once; return (status, sent_now).

    Holds a row lock while reserving the delivery. A transport exception marks
    REVIEW_REQUIRED, because the provider may have accepted the message.
    """
    require_paddle_purchase_environment(settings)
    if settings.email_delivery not in {"resend", "nitrosend"}:
        raise ValueError("transactional email delivery is not configured")
    sender = settings.email_from if settings.email_delivery == "resend" else settings.nitrosend_from
    if not sender:
        raise ValueError("email sender is not configured")
    if not settings.license_encryption_key or not settings.license_key_pepper:
        raise ValueError("license secrets are not configured")
    preview = prepare_paddle_license_delivery(db, settings, verifier, transaction_id)
    delivery = db.scalar(select(LicenseDelivery).where(
        LicenseDelivery.license_id == UUID(preview.license_id)
    ).with_for_update())
    if delivery is None:
        raise ValueError("delivery must be registered first")
    if delivery.recipient_hash != email_hash(settings.email_hash_pepper, preview.recipient):
        raise ValueError("delivery recipient mismatch")
    if delivery.status == "SENT":
        return "SENT", False
    if delivery.status != "PREPARED":
        raise ValueError("delivery requires manual review before retry")
    license_row = db.get(License, UUID(preview.license_id))
    if license_row is None or license_row.status != "ACTIVE":
        raise ValueError("license is no longer active")
    raw_key = LicenseKeyCipher(settings.license_encryption_key).decrypt(
        license_row.provider_license_key_ciphertext
    )
    if license_key_hash(settings.license_key_pepper, raw_key) != license_row.license_key_hash:
        raise ValueError("stored license key integrity failed")
    payload_factory = license_email_payload if settings.email_delivery == "resend" else nitrosend_license_payload
    payload = payload_factory(
        sender=sender,
        recipient=preview.recipient,
        license_key=raw_key,
    )
    # Commit a durable reservation and its start time before calling the provider.
    delivery.status = "SENDING"
    delivery.sending_started_at = datetime.now(UTC)
    db.commit()
    try:
        message_id = resend.send(payload=payload, delivery_id=str(delivery.id))
    except Exception:
        delivery.status = "REVIEW_REQUIRED"
        db.commit()
        raise
    delivery.provider_message_id = message_id
    delivery.status = "SENT"
    delivery.sent_at = datetime.now(UTC)
    db.commit()
    return "SENT", True
