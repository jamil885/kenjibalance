from datetime import UTC, datetime

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.models.license_delivery import LicenseDelivery
from app.models.webhook_event import WebhookEvent
from app.security.hashing import email_hash
from app.services.paddle_historical_reconcile import (
    MAIN_EVENT_ID, MAIN_TRANSACTION_ID, reconcile_existing_main_purchase,
)
from app.services.paddle_issuance import create_pending_paddle_license


class FakeVerifier:
    def __init__(self, refunded=False, email="buyer@example.com"):
        self.refunded = refunded
        self.email = email

    def verify_main_purchase(self, tx):
        return tx, self.email

    def verify_no_refund(self, tx):
        if self.refunded:
            raise ValueError("refund detected")


def setup(db, settings):
    cfg = settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "database_url": "postgresql+psycopg://localhost/kenjibalance_paddle_test",
        "license_key_pepper": "historic-reconcile-test-license-pepper",
        "license_encryption_key": Fernet.generate_key().decode(),
    })
    license_row, _ = create_pending_paddle_license(
        db, transaction_id=MAIN_TRANSACTION_ID, email="buyer@example.com",
        email_pepper=cfg.email_hash_pepper,
        license_pepper=cfg.license_key_pepper,
        encryption_key=cfg.license_encryption_key,
    )
    license_row.status = "ACTIVE"
    event = WebhookEvent(
        provider="paddle", dedupe_key=MAIN_EVENT_ID,
        event_type="transaction.completed", transaction_id=None,
        status="RECEIVED", received_at=datetime.now(UTC),
    )
    delivery = LicenseDelivery(
        license_id=license_row.id,
        recipient_hash=email_hash(cfg.email_hash_pepper, "buyer@example.com"),
        status="SENT", provider_message_id="msg_test",
        created_at=datetime.now(UTC), sent_at=datetime.now(UTC),
    )
    db.add_all([event, delivery])
    db.commit()
    return cfg, event, delivery


def test_readonly_then_reconcile_existing_delivered_license(db, settings):
    cfg, event, delivery = setup(db, settings)
    mapping = {MAIN_EVENT_ID: MAIN_TRANSACTION_ID}
    assert reconcile_existing_main_purchase(db, cfg, FakeVerifier(), mapping) == "VERIFIED_READ_ONLY"
    db.refresh(event)
    assert event.status == "RECEIVED"
    assert event.transaction_id is None
    assert reconcile_existing_main_purchase(db, cfg, FakeVerifier(), mapping, execute=True) == "RECONCILED"
    db.refresh(event)
    assert (event.status, event.transaction_id) == ("PROCESSED", MAIN_TRANSACTION_ID)
    assert reconcile_existing_main_purchase(db, cfg, FakeVerifier(), mapping, execute=True) == "RECONCILED"
    db.refresh(delivery)
    assert (delivery.status, delivery.provider_message_id) == ("SENT", "msg_test")


def test_refund_wrong_mapping_or_recipient_blocks_reconcile(db, settings):
    cfg, event, delivery = setup(db, settings)
    for verifier, mapping in [
        (FakeVerifier(), {}),
        (FakeVerifier(refunded=True), {MAIN_EVENT_ID: MAIN_TRANSACTION_ID}),
        (FakeVerifier(email="other@example.com"), {MAIN_EVENT_ID: MAIN_TRANSACTION_ID}),
    ]:
        with pytest.raises(ValueError):
            reconcile_existing_main_purchase(db, cfg, verifier, mapping, execute=True)
    db.refresh(event)
    assert event.status == "RECEIVED"
    assert event.transaction_id is None


def test_missing_sent_confirmation_blocks_reconcile(db, settings):
    cfg, event, delivery = setup(db, settings)
    delivery.status = "PREPARED"
    db.commit()
    with pytest.raises(ValueError, match="SENT"):
        reconcile_existing_main_purchase(
            db, cfg, FakeVerifier(), {MAIN_EVENT_ID: MAIN_TRANSACTION_ID}, execute=True,
        )


def test_non_sandbox_blocked(db, settings):
    cfg, _, _ = setup(db, settings)
    cfg = cfg.model_copy(update={"environment": "production"})
    with pytest.raises(ValueError, match="Sandbox"):
        reconcile_existing_main_purchase(
            db, cfg, FakeVerifier(), {MAIN_EVENT_ID: MAIN_TRANSACTION_ID}, execute=True,
        )
