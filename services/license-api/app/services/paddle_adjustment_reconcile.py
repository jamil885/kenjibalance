"""Explicit single-event reconciliation for Paddle refunds requiring review.

An operator selects an existing signed event ID. All financial state is
reverified with Paddle before a local entitlement can be revoked. This module
is not scheduled or exposed publicly.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models.webhook_event import WebhookEvent
from app.services.licenses import utcnow
from app.services.paddle_environment import require_paddle_purchase_environment
from app.services.paddle_refund import (
    PaddleRefundReconciliationRequired, revoke_verified_paddle_purchase,
)
from app.services.paddle_verification import (
    PaddleAdjustmentReviewRequired, PaddleVerificationClient,
)


def reconcile_paddle_adjustment(
    db: Session, settings: Settings, verifier: PaddleVerificationClient,
    event_id: str,
) -> str:
    """Resolve one reviewed event, or leave it for review without mutation.

    Returns PROCESSED, REVIEW_REQUIRED, or ALREADY_PROCESSED. Unexpected
    API/provider failures propagate so operators can retry; unknown orders
    remain in REVIEW_REQUIRED rather than being silently discarded.
    """
    require_paddle_purchase_environment(settings)
    if not isinstance(event_id, str) or not event_id.startswith("evt_") or len(event_id) > 128:
        raise ValueError("invalid Paddle event ID")
    event = db.scalar(select(WebhookEvent).where(
        WebhookEvent.provider == "paddle",
        WebhookEvent.dedupe_key == event_id,
        WebhookEvent.event_type.in_(("adjustment.created", "adjustment.updated")),
        WebhookEvent.transaction_id.is_not(None),
    ).with_for_update())
    if event is None:
        raise ValueError("Paddle adjustment event not found")
    if event.status == "PROCESSED":
        return "ALREADY_PROCESSED"
    if event.status != "REVIEW_REQUIRED":
        raise ValueError("only reviewed Paddle adjustment events may be reconciled")

    try:
        verifier.verify_full_adverse_adjustment(event.transaction_id)
    except PaddleAdjustmentReviewRequired:
        return "REVIEW_REQUIRED"

    try:
        revoke_verified_paddle_purchase(db, event.transaction_id)
    except PaddleRefundReconciliationRequired:
        # The purchase might never have been delivered locally. It must not
        # be declared resolved until its absence is verified by an operator.
        return "REVIEW_REQUIRED"

    event.status = "PROCESSED"
    event.processed_at = utcnow()
    db.commit()
    return "PROCESSED"
