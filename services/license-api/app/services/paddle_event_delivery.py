"""Process signed Paddle transaction events into prepared license deliveries.

Explicitly invoked by an operator or a future scheduler; this module never
sends email. Only verified Sandbox base purchases may advance.
"""
import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.services.paddle_environment import require_paddle_purchase_environment
from app.models.webhook_event import WebhookEvent
from app.services.licenses import utcnow
from app.services.paddle_pipeline import prepare_verified_purchase
from app.services.paddle_extra_device import apply_verified_extra_device
from app.services.paddle_verification import PaddleVerificationClient, PaddleVerificationError


logger = logging.getLogger(__name__)


def process_queued_purchase_deliveries(
    db: Session,
    settings: Settings,
    verifier: PaddleVerificationClient,
    *,
    limit: int = 20,
) -> int:
    """Prepare RECEIVED events safely; failures are deferred to the next run.

    Use a database row lock so concurrent PostgreSQL workers do not claim the
    same event. License and delivery uniqueness also protect against retries.
    """
    require_paddle_purchase_environment(settings)
    if not 1 <= limit <= 100:
        raise ValueError("invalid event processing limit")
    count = 0
    deferred_event_ids = set()
    for _ in range(limit):
        event = db.scalar(
            select(WebhookEvent)
            .where(
                WebhookEvent.provider == "paddle",
                WebhookEvent.event_type == "transaction.completed",
                WebhookEvent.transaction_id.is_not(None),
                WebhookEvent.status == "RECEIVED",
                WebhookEvent.id.not_in(deferred_event_ids),
            )
            .order_by(WebhookEvent.received_at.asc())
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if event is None:
            break
        # Ignore simulator events even if an unexpected ID was stored with a transaction.
        if event.dedupe_key.startswith("ntfsimevt_"):
            event.status = "IGNORED"
            event.processed_at = utcnow()
            db.commit()
            continue
        transaction_id = event.transaction_id
        if not event.dedupe_key.startswith("evt_"):
            event.status = "REVIEW_REQUIRED"
            event.processed_at = utcnow()
            db.commit()
            logger.error("Paddle purchase event has unexpected ID; held for review: %s", event.id)
            continue
        # This verifies the transaction and all adjustments with Paddle itself.
        # Prior stages may already be committed when a later stage fails.
        # The idempotent pipeline makes a subsequent authorized retry safe.
        try:
            purchase_kind = verifier.purchase_kind(transaction_id)
            if purchase_kind == "main":
                prepare_verified_purchase(db, settings, verifier, transaction_id)
            elif purchase_kind == "extra_device":
                # A price alone never grants slots: fulfillment re-verifies the
                # entire Paddle transaction, buyer, license and refund status.
                apply_verified_extra_device(db, settings, verifier, transaction_id)
            else:
                raise ValueError("unrecognized Paddle purchase kind")
        except (PaddleVerificationError, ValueError):
            # Isolate this event for the current run. Leave it RECEIVED so a
            # later worker cycle can retry after transient/provider issues;
            # already-committed idempotent stages remain safe to resume.
            deferred_event_ids.add(event.id)
            db.rollback()
            logger.exception("Paddle purchase event deferred for retry: %s", event.id)
            continue

        event.status = "PROCESSED"
        event.processed_at = utcnow()
        db.commit()
        count += 1
    return count
