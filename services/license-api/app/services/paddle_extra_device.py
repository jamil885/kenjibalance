"""Idempotent paid device-slot fulfillment, not wired to HTTP or workers yet."""
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models.license import License
from app.models.purchase import LicensePurchase
from app.security.hashing import email_hash
from app.services.paddle_environment import require_paddle_purchase_environment
from app.services.paddle_verification import PaddleVerificationClient


def apply_verified_extra_device(
    db: Session,
    settings: Settings,
    verifier: PaddleVerificationClient,
    transaction_id: str,
) -> tuple[int, bool]:
    """Return (effective limit, newly applied); rejects unverified purchases.

    Check payment directly with Paddle, then transaction refunds before any
    entitlement mutation. Lock the license row to serialize grants. The
    database has a unique constraint on purchase provider_order_id.
    """
    require_paddle_purchase_environment(settings)
    verified_id, buyer_email, target_id = verifier.verify_extra_device_purchase(transaction_id)
    if verified_id != transaction_id:
        raise ValueError("Paddle transaction identity mismatch")
    verifier.verify_no_refund(transaction_id)

    license_row = db.scalar(
        select(License).where(License.id == UUID(target_id)).with_for_update()
    )
    if (
        license_row is None
        or license_row.provider != "paddle"
        or license_row.status != "ACTIVE"
        or license_row.email_hash != email_hash(settings.email_hash_pepper, buyer_email)
    ):
        raise ValueError("extra-device purchase does not match an active Paddle license")

    previous = db.scalar(
        select(LicensePurchase).where(LicensePurchase.provider_order_id == transaction_id)
    )
    if previous is not None:
        if (
            previous.license_id != license_row.id
            or previous.type != "EXTRA_DEVICE"
            or previous.status != "COMPLETED"
            or previous.quantity != 1
        ):
            raise ValueError("purchase ID is already associated with a different order")
        return license_row.effective_device_limit, False

    now = datetime.now(UTC)
    db.add(LicensePurchase(
        license_id=license_row.id,
        provider_order_id=transaction_id,
        provider_variant_id=settings.paddle_extra_device_price_id,
        type="EXTRA_DEVICE",
        quantity=1,
        amount_minor=5000,
        currency="USD",
        status="COMPLETED",
        created_at=now,
    ))
    license_row.extra_device_slots += 1
    license_row.updated_at = now
    db.commit()
    return license_row.effective_device_limit, True
