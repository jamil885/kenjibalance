"""Read-only aggregate visibility into Paddle adjustment event backlog."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.webhook_event import WebhookEvent


def adjustment_queue_summary(db: Session) -> dict[str, int]:
    """Return only aggregate counts, never buyer data or transaction IDs."""
    statuses = ("RECEIVED", "REVIEW_REQUIRED", "PROCESSED")
    rows = db.execute(
        select(WebhookEvent.status, func.count(WebhookEvent.id))
        .where(
            WebhookEvent.provider == "paddle",
            WebhookEvent.event_type.in_(("adjustment.created", "adjustment.updated")),
            WebhookEvent.transaction_id.is_not(None),
            WebhookEvent.dedupe_key.like("evt_%"),
            WebhookEvent.status.in_(statuses),
        )
        .group_by(WebhookEvent.status)
    ).all()
    counts = {status: count for status, count in rows}
    return {
        "queued": counts.get("RECEIVED", 0),
        "review_required": counts.get("REVIEW_REQUIRED", 0),
        "processed": counts.get("PROCESSED", 0),
    }
