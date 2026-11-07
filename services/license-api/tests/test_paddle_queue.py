from datetime import UTC, datetime

from cryptography.fernet import Fernet
from sqlalchemy import select

from app.models.license import License
from app.models.webhook_event import WebhookEvent
from app.services.paddle_queue import process_queued_purchases


class FakeVerifier:
    def __init__(self):
        self.calls = []

    def verify_no_refund(self, transaction_id):
        self.refund_checked = getattr(self, "refund_checked", []) + [transaction_id]

    def verify_main_purchase(self, transaction_id):
        self.calls.append(transaction_id)
        return transaction_id, "buyer@example.com"


def test_only_real_queued_transaction_can_stage_a_pending_license(db, settings):
    cfg = settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "license_key_pepper": "paddle-queue-license-pepper-for-test",
        "license_encryption_key": Fernet.generate_key().decode(),
    })
    for event_id, transaction in [
        ("ntfsimevt_123", None),
        ("evt_real123", "txn_real123"),
    ]:
        db.add(WebhookEvent(
            provider="paddle", dedupe_key=event_id,
            event_type="transaction.completed", status="RECEIVED",
            transaction_id=transaction, received_at=datetime.now(UTC),
        ))
    db.commit()
    verifier = FakeVerifier()
    assert process_queued_purchases(db, cfg, verifier) == 1
    assert process_queued_purchases(db, cfg, verifier) == 0
    assert verifier.calls == ["txn_real123"]
    assert verifier.refund_checked == ["txn_real123"]
    pending = db.scalars(select(License)).all()
    assert len(pending) == 1
    assert pending[0].status == "PENDING"
    simulation = db.scalar(select(WebhookEvent).where(
        WebhookEvent.dedupe_key == "ntfsimevt_123",
    ))
    assert simulation.status == "RECEIVED"


def test_processor_rejects_non_sandbox_environment(db, settings):
    cfg = settings.model_copy(update={"environment": "production", "paddle_sandbox": False})
    import pytest
    with pytest.raises(ValueError, match="sandbox-only"):
        process_queued_purchases(db, cfg, FakeVerifier())


def test_refunded_purchase_is_not_staged_or_marked_processed(db, settings):
    import pytest
    event = WebhookEvent(
        provider="paddle", dedupe_key="evt_refunded",
        event_type="transaction.completed", status="RECEIVED",
        transaction_id="txn_refunded", received_at=datetime.now(UTC),
    )
    db.add(event)
    db.commit()

    class RefundedVerifier(FakeVerifier):
        def verify_no_refund(self, transaction_id):
            raise ValueError("refunded or disputed transaction")

    with pytest.raises(ValueError, match="refunded"):
        process_queued_purchases(db, settings.model_copy(update={
            "environment": "development",
            "paddle_sandbox": True,
        }), RefundedVerifier())
    db.refresh(event)
    assert event.status == "RECEIVED"
    assert db.scalars(select(License)).all() == []
