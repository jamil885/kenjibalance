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


def test_refund_leaves_event_unprocessed_and_no_license(db, settings):
    cfg = sandbox(settings)
    row = event(db, "evt_pipeline_delivery_2", "txn_pipeline_delivery_2")
    with pytest.raises(ValueError, match="refund"):
        process_queued_purchase_deliveries(db, cfg, FakeVerifier(refunded=True))
    db.refresh(row)
    assert row.status == "RECEIVED"
    assert db.scalars(select(License)).all() == []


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
