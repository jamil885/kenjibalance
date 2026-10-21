"""Prepare delivery of an existing Paddle license without exposing its key.

No emails are sent by this module. Email sending requires an explicit delivery
service and durable delivery state to protect against duplicate messages.
"""
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models.license import License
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
    if settings.environment != "development" or not settings.paddle_sandbox:
        raise ValueError("Paddle delivery preview is sandbox-only")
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
