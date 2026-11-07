from datetime import UTC, datetime, timedelta

from cryptography.fernet import Fernet

import pytest

from app.services.paddle_delivery import register_paddle_delivery
from app.services.paddle_issuance import create_pending_paddle_license
from app.services.paddle_send import (
    review_stale_paddle_deliveries,
    send_prepared_paddle_license,
)


class Verifier:
    def verify_main_purchase(self, transaction_id):
        return transaction_id, "buyer@example.com"

    def verify_no_refund(self, transaction_id):
        return None


class FakeResend:
    def __init__(self, fails=False):
        self.calls = []
        self.fails = fails

    def send(self, *, payload, delivery_id):
        self.calls.append((payload, delivery_id))
        if self.fails:
            raise TimeoutError("unknown provider result")
        return "email_123"


def setup(db, settings):
    cfg = settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "email_delivery": "resend",
        "email_from": "KenjiBalance <licenses@example.com>",
        "resend_api_key": "mock-resend",
        "license_key_pepper": "paddle-send-license-pepper-for-tests",
        "license_encryption_key": Fernet.generate_key().decode(),
    })
    row, raw = create_pending_paddle_license(
        db, transaction_id="txn_delivery_send",
        email="buyer@example.com",
        email_pepper=cfg.email_hash_pepper,
        license_pepper=cfg.license_key_pepper,
        encryption_key=cfg.license_encryption_key,
    )
    row.status = "ACTIVE"
    db.commit()
    delivery, created = register_paddle_delivery(db, cfg, Verifier(), "txn_delivery_send")
    assert created
    return cfg, row, raw, delivery


def test_send_once_and_repeat_does_not_send_again(db, settings):
    cfg, row, raw_key, delivery = setup(db, settings)
    resend = FakeResend()
    assert send_prepared_paddle_license(
        db, cfg, Verifier(), resend, "txn_delivery_send"
    ) == ("SENT", True)
    assert resend.calls[0][0]["to"] == ["buyer@example.com"]
    assert raw_key in resend.calls[0][0]["html"]
    db.refresh(delivery)
    assert delivery.sending_started_at is not None
    assert send_prepared_paddle_license(
        db, cfg, Verifier(), resend, "txn_delivery_send"
    ) == ("SENT", False)
    assert len(resend.calls) == 1


def test_unknown_send_result_requires_review_not_retry(db, settings):
    cfg, row, raw_key, delivery = setup(db, settings)
    resend = FakeResend(fails=True)
    with pytest.raises(TimeoutError):
        send_prepared_paddle_license(db, cfg, Verifier(), resend, "txn_delivery_send")
    db.refresh(delivery)
    assert delivery.status == "REVIEW_REQUIRED"
    assert delivery.sending_started_at is not None
    with pytest.raises(ValueError, match="manual review"):
        send_prepared_paddle_license(db, cfg, Verifier(), resend, "txn_delivery_send")
    assert len(resend.calls) == 1


def test_unregistered_delivery_cannot_send(db, settings):
    cfg, row, raw_key, delivery = setup(db, settings)
    db.delete(delivery)
    db.commit()
    with pytest.raises(ValueError, match="registered"):
        send_prepared_paddle_license(db, cfg, Verifier(), FakeResend(), "txn_delivery_send")


def test_production_cannot_use_manual_delivery(db, settings):
    cfg, row, raw_key, delivery = setup(db, settings)
    cfg = cfg.model_copy(update={"environment": "production"})
    with pytest.raises(ValueError, match="not enabled for this environment"):
        send_prepared_paddle_license(db, cfg, Verifier(), FakeResend(), "txn_delivery_send")


def test_stale_sending_delivery_moves_to_review_required(db, settings):
    cfg, row, raw_key, delivery = setup(db, settings)
    now = datetime.now(UTC)
    delivery.status = "SENDING"
    delivery.sending_started_at = now - timedelta(minutes=20)
    db.commit()

    assert review_stale_paddle_deliveries(db, now=now) == 1

    db.refresh(delivery)
    assert delivery.status == "REVIEW_REQUIRED"


def test_recent_sending_delivery_is_not_changed(db, settings):
    cfg, row, raw_key, delivery = setup(db, settings)
    now = datetime.now(UTC)
    delivery.status = "SENDING"
    delivery.sending_started_at = now - timedelta(minutes=2)
    db.commit()

    assert review_stale_paddle_deliveries(db, now=now) == 0

    db.refresh(delivery)
    assert delivery.status == "SENDING"


def test_sending_delivery_without_start_time_is_not_changed(db, settings):
    cfg, row, raw_key, delivery = setup(db, settings)
    delivery.status = "SENDING"
    delivery.sending_started_at = None
    db.commit()

    assert review_stale_paddle_deliveries(db) == 0

    db.refresh(delivery)
    assert delivery.status == "SENDING"


def test_stale_delivery_review_respects_batch_limit(db, settings):
    cfg, row, raw_key, delivery = setup(db, settings)
    now = datetime.now(UTC)

    deliveries = [delivery]
    for index in range(2):
        license_row, _ = create_pending_paddle_license(
            db,
            transaction_id=f"txn_stale_batch_{index}",
            email="buyer@example.com",
            email_pepper=cfg.email_hash_pepper,
            license_pepper=cfg.license_key_pepper,
            encryption_key=cfg.license_encryption_key,
        )
        license_row.status = "ACTIVE"
        db.commit()
        item, _ = register_paddle_delivery(
            db, cfg, Verifier(), f"txn_stale_batch_{index}"
        )
        deliveries.append(item)

    for item in deliveries:
        item.status = "SENDING"
        item.sending_started_at = now - timedelta(minutes=20)
    db.commit()

    assert review_stale_paddle_deliveries(db, now=now, limit=2) == 2

    statuses = [db.get(type(item), item.id).status for item in deliveries]
    assert statuses.count("REVIEW_REQUIRED") == 2
    assert statuses.count("SENDING") == 1
