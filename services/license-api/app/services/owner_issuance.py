"""Issue a permanent owner license without representing a purchase.

This is an offline/internal operation only. It is deliberately not exposed by
an HTTP endpoint and never creates a provider order or purchase record.
"""
from datetime import UTC, datetime
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.license import License
from app.security.hashing import email_hash, license_key_hash
from app.services.license_crypto import LicenseKeyCipher
from app.services.paddle_keys import generate_license_key


def create_owner_license(
    db: Session,
    *,
    email: str,
    email_pepper: str,
    license_pepper: str,
    encryption_key: str,
) -> tuple[License, str]:
    """Create one ACTIVE perpetual owner license and return its key once.

    The caller owns the transaction and must explicitly commit. Duplicate
    owner licenses for the same normalized email are rejected.
    """
    normalized_email = email.strip()
    if not normalized_email or "@" not in normalized_email:
        raise ValueError("expected a valid owner email")
    if not email_pepper or not license_pepper or not encryption_key:
        raise ValueError("owner license security settings are required")

    owner_email_hash = email_hash(email_pepper, normalized_email)
    existing = db.scalar(
        select(License.id).where(
            License.provider == "owner",
            License.product == "kenjibalance",
            License.email_hash == owner_email_hash,
        ).limit(1)
    )
    if existing is not None:
        raise ValueError("an owner license already exists for this email")

    raw_key = generate_license_key()
    now = datetime.now(UTC)
    row = License(
        provider="owner",
        provider_license_id=f"owner_{uuid.uuid4().hex}",
        provider_order_id=None,
        provider_license_key_ciphertext=LicenseKeyCipher(encryption_key).encrypt(raw_key),
        license_key_hash=license_key_hash(license_pepper, raw_key),
        email_hash=owner_email_hash,
        product="kenjibalance",
        generation=1,
        base_device_limit=2,
        extra_device_slots=0,
        status="ACTIVE",
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.flush()
    return row, raw_key
