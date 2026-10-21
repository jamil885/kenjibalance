"""Explicit, sandbox-only activation of a staged Paddle purchase.

Never invoked by incoming webhooks. A verified purchase and adjustment check
must both succeed before transitioning PENDING to ACTIVE.
"""
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models.license import License
from app.security.hashing import email_hash
from app.services.paddle_verification import PaddleVerificationClient


def activate_verified_paddle_license(
    db: Session,
    settings: Settings,
    verifier: PaddleVerificationClient,
    transaction_id: str,
) -> tuple[License, bool]:
    if settings.environment != "development" or not settings.paddle_sandbox:
        raise ValueError("manual Paddle activation is sandbox-only")
    verified_id, email = verifier.verify_main_purchase(transaction_id)
    if verified_id != transaction_id:
        raise ValueError("Paddle verified ID mismatch")
    verifier.verify_no_refund(transaction_id)
    row = db.scalar(select(License).where(
        License.provider == "paddle", License.provider_order_id == transaction_id,
    ).with_for_update())
    if row is None:
        raise ValueError("purchase has not been staged")
    if row.email_hash != email_hash(settings.email_hash_pepper, email):
        raise ValueError("buyer email does not match staged license")
    if row.status == "ACTIVE":
        return row, False
    if row.status != "PENDING":
        raise ValueError("license cannot be activated from this state")
    row.status = "ACTIVE"
    row.updated_at = datetime.now(UTC)
    db.commit()
    return row, True
