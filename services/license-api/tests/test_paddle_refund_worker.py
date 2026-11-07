"""Adjustment queue must never revoke solely on a signed webhook."""
from datetime import UTC, datetime
from uuid import uuid4


from app.models.license import License
from app.models.webhook_event import WebhookEvent
from app.services.paddle_refund_worker import process_queued_paddle_adjustments
from app.services.paddle_verification import PaddleAdjustmentReviewRequired, PaddleVerificationError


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
            raise PaddleAdjustmentReviewRequired("Paddle adjustment requires manual review")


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
    assert process_queued_paddle_adjustments(db, cfg, Verifier(False)) == 0
    db.refresh(license_row)
    db.refresh(event)
    assert license_row.status == "ACTIVE"
    assert event.status == "REVIEW_REQUIRED"


def test_pending_adjustment_does_not_block_newer_approved_refund(db, settings):
    cfg = settings.model_copy(update={"environment": "development", "paddle_sandbox": True})
    license_row = add_license(db)
    pending = add_adjustment(db, event_id="evt_pending_adjustment")
    approved = add_adjustment(db, event_id="evt_approved_adjustment")
    class ApprovesSecond:
        def __init__(self):
            self.count = 0

        def verify_full_adverse_adjustment(self, txn):
            self.count += 1
            if self.count == 1:
                raise PaddleAdjustmentReviewRequired("pending approval")
    verifier = ApprovesSecond()
    assert process_queued_paddle_adjustments(db, cfg, verifier) == 1
    db.refresh(license_row)
    db.refresh(pending)
    db.refresh(approved)
    assert pending.status == "REVIEW_REQUIRED"
    assert approved.status == "PROCESSED"
    assert license_row.status == "REFUNDED"


def test_provider_api_failure_is_deferred_and_does_not_block_later_adjustment(db, settings):
    cfg = settings.model_copy(update={"environment": "development", "paddle_sandbox": True})
    license_row = add_license(db)
    failed = add_adjustment(db, event_id="evt_provider_down")
    later = add_adjustment(db, event_id="evt_provider_recovered")

    class FailsOnce:
        def __init__(self):
            self.calls = 0

        def verify_full_adverse_adjustment(self, txn):
            self.calls += 1
            if self.calls == 1:
                raise PaddleVerificationError("Paddle unavailable")

    verifier = FailsOnce()
    assert process_queued_paddle_adjustments(db, cfg, verifier) == 1
    db.refresh(license_row)
    db.refresh(failed)
    db.refresh(later)
    assert license_row.status == "REFUNDED"
    assert failed.status == "RECEIVED"
    assert later.status == "PROCESSED"

    assert process_queued_paddle_adjustments(db, cfg, verifier) == 1
    db.refresh(failed)
    assert failed.status == "PROCESSED"

def test_simulator_adjustment_is_ignored(db, settings):
    cfg = settings.model_copy(update={"environment": "development", "paddle_sandbox": True})
    license_row = add_license(db)
    event = add_adjustment(db, event_id="ntfsimevt_refund_worker")
    assert process_queued_paddle_adjustments(db, cfg, Verifier(True)) == 0
    db.refresh(license_row)
    db.refresh(event)
    assert license_row.status == "ACTIVE"
    assert event.status == "IGNORED"


def test_unknown_refund_is_held_and_does_not_block_known_refund(db, settings):
    cfg = settings.model_copy(update={"environment": "development", "paddle_sandbox": True})
    known = add_license(db)
    unknown = WebhookEvent(
        provider="paddle", dedupe_key="evt_unknown_before_purchase",
        event_type="adjustment.updated", transaction_id="txn_unknown_before_purchase",
        status="RECEIVED", received_at=datetime(2026, 1, 1, tzinfo=UTC),
        processed_at=None,
    )
    db.add(unknown)
    db.commit()
    approved = add_adjustment(db, event_id="evt_known_after_unknown")
    assert process_queued_paddle_adjustments(db, cfg, Verifier(True)) == 1
    db.refresh(unknown)
    db.refresh(approved)
    db.refresh(known)
    assert unknown.status == "REVIEW_REQUIRED"
    assert approved.status == "PROCESSED"
    assert known.status == "REFUNDED"
    assert process_queued_paddle_adjustments(db, cfg, Verifier(True)) == 0



def test_unexpected_event_id_is_held_and_does_not_block_later_adjustment(db, settings):
    cfg = settings.model_copy(update={"environment": "development", "paddle_sandbox": True})
    license_row = add_license(db)
    unexpected = add_adjustment(db, event_id="bad_event_id")
    valid = add_adjustment(db, event_id="evt_valid_after_unexpected")
    verifier = Verifier(True)

    assert process_queued_paddle_adjustments(db, cfg, verifier) == 1
    db.refresh(unexpected)
    db.refresh(valid)
    db.refresh(license_row)
    assert unexpected.status == "REVIEW_REQUIRED"
    assert unexpected.processed_at is not None
    assert valid.status == "PROCESSED"
    assert license_row.status == "REFUNDED"
    assert verifier.calls == ["txn_refund_worker"]
