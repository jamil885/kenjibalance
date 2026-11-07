"""Manual reconciliation must not revoke from webhook data alone."""
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.models.license import License
from app.models.webhook_event import WebhookEvent
from app.services.paddle_adjustment_reconcile import reconcile_paddle_adjustment
from app.services.paddle_verification import (
    PaddleAdjustmentReviewRequired, PaddleVerificationError,
)


def setup_review(db, *, with_license=True):
    now = datetime.now(UTC)
    license_row = None
    if with_license:
        license_row = License(
            id=uuid4(), provider="paddle", provider_license_id="txn_reconcile",
            provider_order_id="txn_reconcile", provider_license_key_ciphertext="encrypted",
            license_key_hash=b"m"*32, email_hash=b"n"*32,
            product="kenjibalance", generation=1, base_device_limit=2,
            extra_device_slots=0, status="ACTIVE", created_at=now, updated_at=now,
        )
        db.add(license_row)
    event = WebhookEvent(provider="paddle", dedupe_key="evt_reconcile",
        event_type="adjustment.updated", transaction_id="txn_reconcile",
        status="REVIEW_REQUIRED", received_at=now, processed_at=now)
    db.add(event)
    db.commit()
    return license_row, event


class Verifier:
    def __init__(self, mode):
        self.mode = mode
        self.calls = []

    def verify_full_adverse_adjustment(self, txn):
        self.calls.append(txn)
        if self.mode == "pending":
            raise PaddleAdjustmentReviewRequired("pending")
        if self.mode == "down":
            raise PaddleVerificationError("API error")


def cfg(settings):
    return settings.model_copy(update={"environment": "development", "paddle_sandbox": True})


def test_reconcile_approved_refund_and_idempotency(db, settings):
    license_row, event = setup_review(db)
    verifier = Verifier("approved")
    assert reconcile_paddle_adjustment(db, cfg(settings), verifier, event.dedupe_key) == "PROCESSED"
    db.refresh(license_row)
    db.refresh(event)
    assert license_row.status == "REFUNDED"
    assert event.status == "PROCESSED"
    assert reconcile_paddle_adjustment(db, cfg(settings), verifier, event.dedupe_key) == "ALREADY_PROCESSED"
    assert verifier.calls == ["txn_reconcile"]


def test_pending_reconciliation_leaves_license_active(db, settings):
    license_row, event = setup_review(db)
    assert reconcile_paddle_adjustment(db, cfg(settings), Verifier("pending"), event.dedupe_key) == "REVIEW_REQUIRED"
    db.refresh(license_row)
    db.refresh(event)
    assert license_row.status == "ACTIVE"
    assert event.status == "REVIEW_REQUIRED"


def test_missing_local_purchase_stays_under_review(db, settings):
    _, event = setup_review(db, with_license=False)
    assert reconcile_paddle_adjustment(db, cfg(settings), Verifier("approved"), event.dedupe_key) == "REVIEW_REQUIRED"
    db.refresh(event)
    assert event.status == "REVIEW_REQUIRED"


def test_paddle_outage_does_not_clear_review(db, settings):
    license_row, event = setup_review(db)
    with pytest.raises(PaddleVerificationError):
        reconcile_paddle_adjustment(db, cfg(settings), Verifier("down"), event.dedupe_key)
    db.rollback()
    db.refresh(license_row)
    db.refresh(event)
    assert license_row.status == "ACTIVE"
    assert event.status == "REVIEW_REQUIRED"


def test_reconciliation_rejects_unknown_and_invalid_events(db, settings):
    _, event = setup_review(db)
    with pytest.raises(ValueError, match="invalid"):
        reconcile_paddle_adjustment(db, cfg(settings), Verifier("approved"), "bad-event")
    with pytest.raises(ValueError, match="not found"):
        reconcile_paddle_adjustment(db, cfg(settings), Verifier("approved"), "evt_not_found")
    event.status = "RECEIVED"
    db.commit()
    with pytest.raises(ValueError, match="only reviewed"):
        reconcile_paddle_adjustment(db, cfg(settings), Verifier("approved"), event.dedupe_key)
