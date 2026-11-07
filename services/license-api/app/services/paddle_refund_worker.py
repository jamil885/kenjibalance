"""Process signed, queued Paddle adjustment events only after API verification."""
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models.webhook_event import WebhookEvent
from app.services.licenses import utcnow
from app.services.paddle_environment import require_paddle_purchase_environment
from app.services.paddle_refund import PaddleRefundReconciliationRequired, revoke_verified_paddle_purchase
from app.services.paddle_verification import (
    PaddleAdjustmentReviewRequired, PaddleVerificationClient, PaddleVerificationError,
)


logger = logging.getLogger(__name__)


def process_queued_paddle_adjustments(
    db: Session, settings: Settings, verifier: PaddleVerificationClient, *,
    limit: int = 20,
) -> int:
    """Reject uncertain/partial adjustments for review; retry is idempotent."""
    require_paddle_purchase_environment(settings)
    if not 1 <= limit <= 100:
        raise ValueError("invalid adjustment processing limit")
    processed = 0
    deferred_event_ids = set()
    for _ in range(limit):
        event = db.scalar(
            select(WebhookEvent).where(
                WebhookEvent.provider == "paddle",
                WebhookEvent.event_type.in_(("adjustment.created", "adjustment.updated")),
                WebhookEvent.transaction_id.is_not(None),
                WebhookEvent.status == "RECEIVED",
                WebhookEvent.id.not_in(deferred_event_ids),
            ).order_by(WebhookEvent.received_at.asc()).limit(1)
            .with_for_update(skip_locked=True)
        )
        if event is None:
            break
        if event.dedupe_key.startswith("ntfsimevt_"):
            event.status = "IGNORED"
            event.processed_at = utcnow()
            db.commit()
            continue
        if not event.dedupe_key.startswith("evt_"):
            event.status = "REVIEW_REQUIRED"
            event.processed_at = utcnow()
            db.commit()
            logger.error("Paddle adjustment event has unexpected ID; held for review: %s", event.id)
            continue
        # The stored webhook carries only a transaction link. Revalidate all
        # financial facts independently against Paddle before changing access.
        try:
            verifier.verify_full_adverse_adjustment(event.transaction_id)
        except PaddleAdjustmentReviewRequired:
            # A later adjustment.updated event can handle approval. Keep this
            # event for audit without repeatedly blocking newer adjustments.
            event.status = "REVIEW_REQUIRED"
            event.processed_at = utcnow()
            db.commit()
            continue
        except PaddleVerificationError:
            # Provider/network failures are retryable on the next worker run.
            # Skip this row for the remainder of this run so newer events move.
            deferred_event_ids.add(event.id)
            db.rollback()
            logger.exception("Paddle adjustment event deferred for retry: %s", event.id)
            continue
        try:
            revoke_verified_paddle_purchase(db, event.transaction_id)
        except PaddleRefundReconciliationRequired:
            # The refund might precede local fulfillment; isolate for review.
            event.status = "REVIEW_REQUIRED"
            event.processed_at = utcnow()
            db.commit()
            continue
        event.status = "PROCESSED"
        event.processed_at = utcnow()
        db.commit()
        processed += 1
    return processed
