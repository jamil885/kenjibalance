"""Test $150 license vs $50 device slot routing without contacting Paddle."""
from datetime import UTC, datetime

import pytest

from app.models.webhook_event import WebhookEvent
from app.services import paddle_event_delivery as queue


def add_event(db, txn_id="txn_routing_1", event_id="evt_routing_1"):
    event = WebhookEvent(
        provider="paddle", dedupe_key=event_id,
        event_type="transaction.completed", transaction_id=txn_id,
        status="RECEIVED", received_at=datetime.now(UTC), processed_at=None,
    )
    db.add(event)
    db.commit()
    return event


class Verifier:
    def __init__(self, kind):
        self.kind = kind

    def purchase_kind(self, transaction_id):
        return self.kind


@pytest.mark.parametrize("kind, expected", [
    ("main", "main"),
    ("extra_device", "extra_device"),
])
def test_queue_routes_each_purchase_only_to_correct_service(
    db, settings, monkeypatch, kind, expected
):
    cfg = settings.model_copy(update={
        "environment": "development", "paddle_sandbox": True,
    })
    event = add_event(db)
    calls = []
    monkeypatch.setattr(
        queue, "prepare_verified_purchase",
        lambda *args: calls.append("main"),
    )
    monkeypatch.setattr(
        queue, "apply_verified_extra_device",
        lambda *args: calls.append("extra_device"),
    )
    assert queue.process_queued_purchase_deliveries(db, cfg, Verifier(kind)) == 1
    assert calls == [expected]
    db.refresh(event)
    assert event.status == "PROCESSED"
    assert queue.process_queued_purchase_deliveries(db, cfg, Verifier(kind)) == 0
    assert calls == [expected]


def test_queue_leaves_unknown_price_unprocessed(db, settings, monkeypatch):
    cfg = settings.model_copy(update={
        "environment": "development", "paddle_sandbox": True,
    })
    event = add_event(db)
    monkeypatch.setattr(
        queue, "prepare_verified_purchase",
        lambda *args: pytest.fail("Unknown purchase must never issue a license"),
    )
    monkeypatch.setattr(
        queue, "apply_verified_extra_device",
        lambda *args: pytest.fail("Unknown purchase must never add a device"),
    )
    with pytest.raises(ValueError, match="unrecognized"):
        queue.process_queued_purchase_deliveries(db, cfg, Verifier("invalid"))
    db.rollback()
    db.refresh(event)
    assert event.status == "RECEIVED"


def test_simulated_event_is_never_fulfilled(db, settings, monkeypatch):
    cfg = settings.model_copy(update={
        "environment": "development", "paddle_sandbox": True,
    })
    event = add_event(db, event_id="ntfsimevt_routing_1")
    monkeypatch.setattr(
        queue, "prepare_verified_purchase",
        lambda *args: pytest.fail("Simulator must never issue a license"),
    )
    assert queue.process_queued_purchase_deliveries(db, cfg, Verifier("main")) == 0
    db.refresh(event)
    assert event.status == "IGNORED"
