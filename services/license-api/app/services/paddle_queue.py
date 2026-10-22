"""Manual processor for queued verified Paddle purchases.

Run from services/license-api:
    python -m app.services.paddle_queue

This intentionally does not activate licenses or email customers.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.session import SessionLocal
from app.models.webhook_event import WebhookEvent
from app.services.licenses import utcnow
from app.services.paddle_fulfillment import PaddleFulfillment
from app.services.paddle_verification import PaddleVerificationClient


def process_queued_purchases(db: Session, settings: Settings, verifier: PaddleVerificationClient) -> int:
    if settings.environment != "development" or not settings.paddle_sandbox:
        raise ValueError("Paddle purchase queue processing is sandbox-only")
    events = list(db.scalars(
        select(WebhookEvent).where(
            WebhookEvent.provider == "paddle",
            WebhookEvent.event_type == "transaction.completed",
            WebhookEvent.transaction_id.is_not(None),
            WebhookEvent.status == "RECEIVED",
        ).order_by(WebhookEvent.received_at.asc()).limit(20)
    ))
    count = 0
    fulfillment = PaddleFulfillment(db, settings, verifier)
    for event in events:
        # A Paddle API or refund check failure leaves the event RECEIVED for review/retry.
        verifier.verify_no_refund(event.transaction_id)
        fulfillment.stage_purchase(event.transaction_id)
        event.status = "PROCESSED"
        event.processed_at = utcnow()
        db.commit()
        count += 1
    return count


def main() -> None:
    settings = get_settings()
    if not settings.paddle_sandbox:
        raise RuntimeError("manual Paddle processor is restricted to sandbox")
    with SessionLocal() as db:
        count = process_queued_purchases(db, settings, PaddleVerificationClient(settings))
    print(f"Verified Paddle events staged as PENDING: {count}")


if __name__ == "__main__":
    main()
