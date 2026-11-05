"""Prepare delivery of an existing Paddle license without exposing its key.

No emails are sent by this module. Email sending requires an explicit delivery
service and durable delivery state to protect against duplicate messages.
"""
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.services.paddle_environment import require_paddle_purchase_environment
from app.models.license import License
from app.models.license_delivery import LicenseDelivery
from app.security.hashing import email_hash, license_key_hash
from app.services.license_crypto import LicenseKeyCipher
from app.services.paddle_verification import PaddleVerificationClient


@dataclass(frozen=True)
class LicenseDeliveryPreview:
    transaction_id: str
    recipient: str
    license_id: str
    device_limit: int
    key_integrity_verified: bool


def prepare_paddle_license_delivery(
    db: Session,
    settings: Settings,
    verifier: PaddleVerificationClient,
    transaction_id: str,
) -> LicenseDeliveryPreview:
    """Validate the recipient and encrypted key, without returning plaintext."""
    require_paddle_purchase_environment(settings)
    if not settings.license_key_pepper or not settings.license_encryption_key:
        raise ValueError("license secrets are not configured")
    verified_id, email = verifier.verify_main_purchase(transaction_id)
    if verified_id != transaction_id:
        raise ValueError("verified Paddle transaction mismatch")
    verifier.verify_no_refund(transaction_id)
    row = db.scalar(select(License).where(
        License.provider == "paddle",
        License.provider_order_id == transaction_id,
    ))
    if row is None or row.status != "ACTIVE":
        raise ValueError("Paddle license must be active before delivery")
    if row.email_hash != email_hash(settings.email_hash_pepper, email):
        raise ValueError("buyer email does not match license")
    key = LicenseKeyCipher(settings.license_encryption_key).decrypt(
        row.provider_license_key_ciphertext
    )
    if not key.startswith("KB-") or row.license_key_hash != license_key_hash(
        settings.license_key_pepper, key
    ):
        raise ValueError("stored license key failed integrity verification")
    return LicenseDeliveryPreview(
        transaction_id=transaction_id,
        recipient=email,
        license_id=str(row.id),
        device_limit=row.effective_device_limit,
        key_integrity_verified=True,
    )


def register_paddle_delivery(
    db: Session,
    settings: Settings,
    verifier: PaddleVerificationClient,
    transaction_id: str,
) -> tuple[LicenseDelivery, bool]:
    """Record intent to deliver, without sending or exposing license keys.

    Unique license_id prevents duplicate records. A delivery already marked
    SENT is never reset to PREPARED. Caller can rerun safely.
    """
    preview = prepare_paddle_license_delivery(
        db, settings, verifier, transaction_id
    )
    from uuid import UUID
    license_id = UUID(preview.license_id)
    existing = db.scalar(select(LicenseDelivery).where(
        LicenseDelivery.license_id == license_id
    ))
    if existing is not None:
        if existing.recipient_hash != email_hash(settings.email_hash_pepper, preview.recipient):
            raise ValueError("saved delivery recipient does not match Paddle")
        return existing, False
    row = LicenseDelivery(
        license_id=license_id,
        recipient_hash=email_hash(settings.email_hash_pepper, preview.recipient),
        status="PREPARED",
        provider_message_id=None,
        created_at=datetime.now(UTC),
        sent_at=None,
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError as err:
        db.rollback()
        existing = db.scalar(select(LicenseDelivery).where(
            LicenseDelivery.license_id == license_id
        ))
        if existing is None:
            raise
        if existing.recipient_hash != email_hash(settings.email_hash_pepper, preview.recipient):
            raise ValueError("saved delivery recipient does not match Paddle") from err
        return existing, False
    return row, True
