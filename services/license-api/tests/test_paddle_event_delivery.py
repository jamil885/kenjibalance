from datetime import UTC, datetime

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.models.license import License
from app.models.license_delivery import LicenseDelivery
from app.models.webhook_event import WebhookEvent
from app.services.paddle_event_delivery import process_queued_purchase_deliveries


class FakeVerifier:
    def __init__(self, refunded=False):
        self.refunded = refunded
        self.verified = []

    def purchase_kind(self, transaction_id):
        return "main"

    def verify_main_purchase(self, transaction_id):
        self.verified.append(transaction_id)
        return transaction_id, "buyer@example.com"

    def verify_no_refund(self, transaction_id):
        if self.refunded:
            raise ValueError("refund detected")


def sandbox(settings):
    return settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "license_key_pepper": "event-preparation-test-pepper-long",
        "license_encryption_key": Fernet.generate_key().decode(),
    })


def event(db, event_id, transaction):
    row = WebhookEvent(
        provider="paddle", dedupe_key=event_id,
        event_type="transaction.completed", transaction_id=transaction,
        status="RECEIVED", received_at=datetime.now(UTC),
    )
    db.add(row)
    db.commit()
    return row


def test_verified_event_is_prepared_once_and_no_email_sent(db, settings):
    cfg = sandbox(settings)
    row = event(db, "evt_pipeline_delivery_1", "txn_pipeline_delivery_1")
    verifier = FakeVerifier()
    assert process_queued_purchase_deliveries(db, cfg, verifier) == 1
    db.refresh(row)
    assert row.status == "PROCESSED"
    assert len(db.scalars(select(License)).all()) == 1
    assert db.scalar(select(License)).status == "ACTIVE"
    delivery = db.scalar(select(LicenseDelivery))
    assert delivery.status == "PREPARED"
    assert delivery.provider_message_id is None
    assert process_queued_purchase_deliveries(db, cfg, verifier) == 0


def test_refund_leaves_event_retryable_and_does_not_block_later_purchase(db, settings):
    cfg = sandbox(settings)
    refunded = event(db, "evt_pipeline_delivery_2", "txn_pipeline_delivery_2")
    valid = event(db, "evt_pipeline_delivery_3", "txn_pipeline_delivery_3")

    class SelectiveVerifier(FakeVerifier):
        failed_transactions = {"txn_pipeline_delivery_2"}

        def verify_no_refund(self, transaction_id):
            if transaction_id in self.failed_transactions:
                raise ValueError("refund detected")

    verifier = SelectiveVerifier()
    assert process_queued_purchase_deliveries(db, cfg, verifier) == 1
    db.refresh(refunded)
    db.refresh(valid)
    assert refunded.status == "RECEIVED"
    assert valid.status == "PROCESSED"
    assert len(db.scalars(select(License)).all()) == 1

    verifier.failed_transactions.clear()
    assert process_queued_purchase_deliveries(db, cfg, verifier) == 1
    db.refresh(refunded)
    assert refunded.status == "PROCESSED"
    assert len(db.scalars(select(License)).all()) == 2


def test_simulated_event_cannot_issue_license(db, settings):
    cfg = sandbox(settings)
    row = event(db, "ntfsimevt_simulated_3", "txn_fake_3")
    assert process_queued_purchase_deliveries(db, cfg, FakeVerifier()) == 0
    db.refresh(row)
    assert row.status == "IGNORED"
    assert db.scalars(select(License)).all() == []


def test_live_environment_refused(db, settings):
    with pytest.raises(ValueError, match="not enabled for this environment"):
        process_queued_purchase_deliveries(db, settings, FakeVerifier())



def test_unexpected_event_id_is_held_and_does_not_block_later_purchase(db, settings):
    cfg = sandbox(settings)
    unexpected = event(db, "bad_event_id", "txn_unexpected_event")
    valid = event(db, "evt_valid_after_unexpected", "txn_valid_after_unexpected")
    verifier = FakeVerifier()

    assert process_queued_purchase_deliveries(db, cfg, verifier) == 1
    db.refresh(unexpected)
    db.refresh(valid)
    assert unexpected.status == "REVIEW_REQUIRED"
    assert unexpected.processed_at is not None
    assert valid.status == "PROCESSED"
    assert verifier.verified
    assert set(verifier.verified) == {"txn_valid_after_unexpected"}
