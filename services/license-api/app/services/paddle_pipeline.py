"""Sandbox purchase orchestration: verified purchase -> active license -> delivery intent.

This does not send email or process webhooks automatically. A separate
worker will claim PREPARED deliveries after the orchestration is tested.
"""
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.config import Settings
from app.services.paddle_activation import activate_verified_paddle_license
from app.services.paddle_delivery import register_paddle_delivery
from app.services.paddle_fulfillment import PaddleFulfillment
from app.services.paddle_verification import PaddleVerificationClient


@dataclass(frozen=True)
class PurchasePipelineResult:
    transaction_id: str
    license_status: str
    delivery_status: str
    created_license: bool
    activated_license: bool
    created_delivery: bool


def prepare_verified_purchase(
    db: Session,
    settings: Settings,
    verifier: PaddleVerificationClient,
    transaction_id: str,
) -> PurchasePipelineResult:
    """Idempotently prepare a completed base purchase for separate delivery."""
    if settings.environment != "development" or not settings.paddle_sandbox:
        raise ValueError("Paddle purchase orchestration is sandbox-only")
    if not transaction_id.startswith("txn_"):
        raise ValueError("invalid Paddle transaction ID")

    # Refuse all fulfillment if Paddle cannot rule out refunds/disputes.
    verifier.verify_no_refund(transaction_id)
    license_row, created_license = PaddleFulfillment(db, settings, verifier).stage_purchase(
        transaction_id
    )
    license_row, activated_license = activate_verified_paddle_license(
        db, settings, verifier, transaction_id
    )
    delivery, created_delivery = register_paddle_delivery(
        db, settings, verifier, transaction_id
    )
    return PurchasePipelineResult(
        transaction_id=transaction_id,
        license_status=license_row.status,
        delivery_status=delivery.status,
        created_license=created_license,
        activated_license=activated_license,
        created_delivery=created_delivery,
    )
