from datetime import UTC, datetime, timedelta

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.models.license_delivery import LicenseDelivery
from app.models.webhook_event import WebhookEvent
from app.services.paddle_dispatch import prepared_transaction_ids, dispatch_prepared_deliveries
from app.services.paddle_pipeline import prepare_verified_purchase


class Verifier:
    def verify_main_purchase(self, transaction_id):
        return transaction_id, "buyer@example.com"

    def verify_no_refund(self, transaction_id):
        return None


class FakeNitrosend:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def send(self, *, payload, delivery_id):
        self.calls.append((payload, delivery_id))
        if self.fail:
            raise TimeoutError("uncertain acceptance")
        return "ntsmock_1"


def sandbox(settings):
    return settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "email_delivery": "nitrosend",
        "nitrosend_from": "hello@kenjinexa.nitrosend.net",
        "nitrosend_api_key": "fake",
        "license_key_pepper": "paddle-dispatch-test-pepper-long",
        "license_encryption_key": Fernet.generate_key().decode(),
    })


def prepare(db, cfg, transaction_id, *, processed):
    prepare_verified_purchase(db, cfg, Verifier(), transaction_id)
    db.add(WebhookEvent(
        provider="paddle",
        dedupe_key="evt_" + transaction_id,
        event_type="transaction.completed",
        transaction_id=transaction_id,
        status="PROCESSED" if processed else "RECEIVED",
        received_at=datetime.now(UTC),
    ))
    db.commit()


def test_dispatch_only_processed_purchase_once(db, settings):
    cfg = sandbox(settings)
    prepare(db, cfg, "txn_sentonce", processed=True)
    prepare(db, cfg, "txn_unprocessed", processed=False)
    assert prepared_transaction_ids(db, cfg) == ["txn_sentonce"]
    sender = FakeNitrosend()
    assert dispatch_prepared_deliveries(db, cfg, Verifier(), sender) == 1
    assert len(sender.calls) == 1
    assert sender.calls[0][0]["to"] == "buyer@example.com"
    assert dispatch_prepared_deliveries(db, cfg, Verifier(), sender) == 0
    assert len(sender.calls) == 1
    statuses = {row.status for row in db.scalars(select(LicenseDelivery)).all()}
    assert statuses == {"SENT", "PREPARED"}


def test_failed_email_is_not_retried(db, settings):
    cfg = sandbox(settings)
    prepare(db, cfg, "txn_uncertain", processed=True)
    sender = FakeNitrosend(fail=True)
    with pytest.raises(TimeoutError):
        dispatch_prepared_deliveries(db, cfg, Verifier(), sender)
    delivery = db.scalar(select(LicenseDelivery))
    assert delivery.status == "REVIEW_REQUIRED"
    assert dispatch_prepared_deliveries(db, cfg, Verifier(), sender) == 0
    assert len(sender.calls) == 1


def test_stale_sending_reservation_is_read_only_until_explicit_dispatch(db, settings):
    cfg = sandbox(settings)
    prepare(db, cfg, "txn_stale", processed=True)
    delivery = db.scalar(select(LicenseDelivery))
    delivery.status = "SENDING"
    delivery.sending_started_at = datetime.now(UTC) - timedelta(minutes=20)
    db.commit()

    # Queue inspection is used by preview and must never mutate delivery state.
    assert prepared_transaction_ids(db, cfg) == []
    db.refresh(delivery)
    assert delivery.status == "SENDING"

    # The explicit dispatch path performs stale reconciliation, without retry.
    sender = FakeNitrosend()
    assert dispatch_prepared_deliveries(db, cfg, Verifier(), sender) == 0
    db.refresh(delivery)
    assert delivery.status == "REVIEW_REQUIRED"
    assert sender.calls == []


def test_recent_sending_reservation_is_left_alone(db, settings):
    cfg = sandbox(settings)
    prepare(db, cfg, "txn_recent_sending", processed=True)
    delivery = db.scalar(select(LicenseDelivery))
    delivery.status = "SENDING"
    delivery.sending_started_at = datetime.now(UTC) - timedelta(minutes=2)
    db.commit()

    assert prepared_transaction_ids(db, cfg) == []
    db.refresh(delivery)
    assert delivery.status == "SENDING"


def test_no_dispatch_from_other_environment_leaves_database_unchanged(db, settings):
    cfg = sandbox(settings)
    prepare(db, cfg, "txn_live_disabled", processed=True)
    delivery = db.scalar(select(LicenseDelivery))
    delivery.status = "SENDING"
    delivery.sending_started_at = datetime.now(UTC) - timedelta(minutes=20)
    db.commit()

    disabled_live = cfg.model_copy(update={
        "environment": "production",
        "paddle_sandbox": False,
        "licensing_provider": "paddle",
        "paddle_live_processing_enabled": False,
    })
    with pytest.raises(ValueError, match="not enabled for this environment"):
        prepared_transaction_ids(db, disabled_live)
    with pytest.raises(ValueError, match="not enabled for this environment"):
        dispatch_prepared_deliveries(
            db, disabled_live, Verifier(), FakeNitrosend()
        )

    db.refresh(delivery)
    assert delivery.status == "SENDING"


def test_simulator_and_pending_event_do_not_qualify(db, settings):
    cfg = sandbox(settings)
    prepare_verified_purchase(db, cfg, Verifier(), "txn_simulation")
    db.add(WebhookEvent(
        provider="paddle", dedupe_key="ntfsimevt_12345",
        event_type="transaction.completed", transaction_id="txn_simulation",
        status="PROCESSED", received_at=datetime.now(UTC),
    ))
    db.commit()
    assert prepared_transaction_ids(db, cfg) == []
