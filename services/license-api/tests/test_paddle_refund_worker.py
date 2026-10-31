"""Adjustment queue must never revoke solely on a signed webhook."""
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.license import License
from app.models.webhook_event import WebhookEvent
from app.services.paddle_refund_worker import process_queued_paddle_adjustments


def add_license(db):
    now = datetime.now(UTC)
    row = License(id=uuid4(), provider="paddle", provider_license_id="txn_refund_worker",
        provider_order_id="txn_refund_worker",
        provider_license_key_ciphertext="encrypted", license_key_hash=b"q"*32,
        email_hash=b"r"*32, product="kenjibalance", generation=1,
        base_device_limit=2, extra_device_slots=0, status="ACTIVE",
        created_at=now, updated_at=now)
    db.add(row)
    db.commit()
    return row


def add_adjustment(db, event_id="evt_refund_worker"):
    row = WebhookEvent(provider="paddle", dedupe_key=event_id,
        event_type="adjustment.created", transaction_id="txn_refund_worker",
        status="RECEIVED", received_at=datetime.now(UTC), processed_at=None)
    db.add(row)
    db.commit()
    return row


class Verifier:
    def __init__(self, approved):
        self.approved = approved
        self.calls = []

    def verify_full_adverse_adjustment(self, txn):
        self.calls.append(txn)
        if not self.approved:
            raise ValueError("Paddle adjustment requires manual review")


def test_approved_full_refund_revokes_once(db, settings):
    cfg = settings.model_copy(update={"environment": "development", "paddle_sandbox": True})
    license_row = add_license(db)
    event = add_adjustment(db)
    verifier = Verifier(True)
    assert process_queued_paddle_adjustments(db, cfg, verifier) == 1
    db.refresh(license_row)
    db.refresh(event)
    assert license_row.status == "REFUNDED"
    assert event.status == "PROCESSED"
    assert verifier.calls == ["txn_refund_worker"]
    assert process_queued_paddle_adjustments(db, cfg, verifier) == 0


def test_uncertain_adjustment_does_not_revoke(db, settings):
    cfg = settings.model_copy(update={"environment": "development", "paddle_sandbox": True})
    license_row = add_license(db)
    event = add_adjustment(db)
    with pytest.raises(ValueError, match="manual review"):
        process_queued_paddle_adjustments(db, cfg, Verifier(False))
    db.rollback()
    db.refresh(license_row)
    db.refresh(event)
    assert license_row.status == "ACTIVE"
    assert event.status == "RECEIVED"


def test_simulator_adjustment_is_ignored(db, settings):
    cfg = settings.model_copy(update={"environment": "development", "paddle_sandbox": True})
    license_row = add_license(db)
    event = add_adjustment(db, event_id="ntfsimevt_refund_worker")
    assert process_queued_paddle_adjustments(db, cfg, Verifier(True)) == 0
    db.refresh(license_row)
    db.refresh(event)
    assert license_row.status == "ACTIVE"
    assert event.status == "IGNORED"
