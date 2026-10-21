"""Store a provisional Paddle license without granting activation rights.

This is an internal building block, not a purchase-verification or fulfillment flow.
Only a future verified-payment service may promote a pending license to ACTIVE.
"""
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.license import License
from app.security.hashing import email_hash, license_key_hash
from app.services.license_crypto import LicenseKeyCipher
from app.services.paddle_keys import generate_license_key


def create_pending_paddle_license(
    db: Session,
    *,
    transaction_id: str,
    email: str,
    email_pepper: str,
    license_pepper: str,
    encryption_key: str,
) -> tuple[License, str]:
    """Create a PENDING record and return its key once to the trusted caller.

    Does not commit, send email, verify a Paddle payment, or enable activation.
    The caller controls the database transaction. Never call from a simulation.
    """
    if not transaction_id.startswith("txn_") or len(transaction_id) > 128:
        raise ValueError("expected a Paddle transaction ID")
    if not email.strip() or "@" not in email:
        raise ValueError("expected a customer email")

    existing = db.scalar(
        select(License).where(
            License.provider == "paddle",
            License.provider_order_id == transaction_id,
        )
    )
    if existing is not None:
        raise ValueError("Paddle transaction already has a license")

    raw_key = generate_license_key()
    now = datetime.now(UTC)
    row = License(
        provider="paddle",
        provider_license_id=transaction_id,
        provider_order_id=transaction_id,
        provider_license_key_ciphertext=LicenseKeyCipher(encryption_key).encrypt(raw_key),
        license_key_hash=license_key_hash(license_pepper, raw_key),
        email_hash=email_hash(email_pepper, email),
        product="kenjibalance",
        generation=1,
        base_device_limit=2,
        extra_device_slots=0,
        status="PENDING",
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.flush()
    return row, raw_key
