"""Adjustment monitoring is read-only, aggregate and authenticated."""
from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models.webhook_event import WebhookEvent
from app.services.paddle_adjustment_monitor import adjustment_queue_summary


def add_event(db, name, status, *, event_type="adjustment.updated", provider="paddle"):
    db.add(WebhookEvent(
        provider=provider, dedupe_key=name, event_type=event_type,
        transaction_id="txn_monitor_test", status=status,
        received_at=datetime.now(UTC), processed_at=None,
    ))
    db.commit()


def test_adjustment_summary_counts_only_real_paddle_adjustments(db):
    add_event(db, "evt_mon_received", "RECEIVED")
    add_event(db, "evt_mon_review", "REVIEW_REQUIRED")
    add_event(db, "evt_mon_processed", "PROCESSED")
    add_event(db, "ntfsimevt_mon_simulated", "REVIEW_REQUIRED")
    add_event(db, "evt_mon_purchase", "RECEIVED", event_type="transaction.completed")
    add_event(db, "evt_mon_lemon", "RECEIVED", provider="lemonsqueezy")
    before = list(db.scalars(select(WebhookEvent.status).order_by(WebhookEvent.dedupe_key)))
    assert adjustment_queue_summary(db) == {
        "queued": 1, "review_required": 1, "processed": 1,
    }
    after = list(db.scalars(select(WebhookEvent.status).order_by(WebhookEvent.dedupe_key)))
    assert after == before


def test_adjustment_summary_empty(db):
    assert adjustment_queue_summary(db) == {
        "queued": 0, "review_required": 0, "processed": 0,
    }
