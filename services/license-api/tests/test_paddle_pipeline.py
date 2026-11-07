import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.models.license import License
from app.models.license_delivery import LicenseDelivery
from app.services.paddle_pipeline import prepare_verified_purchase


class FakeVerifier:
    def __init__(self, *, refund=False, email="buyer@example.com"):
        self.refund = refund
        self.email = email
        self.refund_checks = 0

    def verify_main_purchase(self, transaction_id):
        return transaction_id, self.email

    def verify_no_refund(self, transaction_id):
        self.refund_checks += 1
        if self.refund:
            raise ValueError("refund or dispute")


def sandbox(settings):
    return settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "license_key_pepper": "paddle-pipeline-key-pepper-for-test",
        "license_encryption_key": Fernet.generate_key().decode(),
    })


def test_pipeline_prepares_once_without_sending(db, settings):
    cfg = sandbox(settings)
    verifier = FakeVerifier()
    first = prepare_verified_purchase(db, cfg, verifier, "txn_pipeline1")
    assert (first.license_status, first.delivery_status) == ("ACTIVE", "PREPARED")
    assert (first.created_license, first.activated_license, first.created_delivery) == (True, True, True)
    again = prepare_verified_purchase(db, cfg, verifier, "txn_pipeline1")
    assert (again.created_license, again.activated_license, again.created_delivery) == (False, False, False)
    assert len(db.scalars(select(License)).all()) == 1
    assert len(db.scalars(select(LicenseDelivery)).all()) == 1
    assert verifier.refund_checks >= 2


def test_refund_prevents_new_license(db, settings):
    with pytest.raises(ValueError, match="refund"):
        prepare_verified_purchase(db, sandbox(settings), FakeVerifier(refund=True), "txn_pipeline2")
    assert db.scalars(select(License)).all() == []


def test_production_refused(db, settings):
    with pytest.raises(ValueError, match="not enabled for this environment"):
        prepare_verified_purchase(db, settings, FakeVerifier(), "txn_pipeline3")


def test_existing_sent_delivery_is_preserved(db, settings):
    cfg = sandbox(settings)
    verifier = FakeVerifier()
    prepare_verified_purchase(db, cfg, verifier, "txn_pipeline4")
    delivery = db.scalar(select(LicenseDelivery))
    delivery.status = "SENT"
    delivery.provider_message_id = "nitrosend-test-123"
    db.commit()
    repeated = prepare_verified_purchase(db, cfg, verifier, "txn_pipeline4")
    assert repeated.delivery_status == "SENT"
    assert not repeated.created_delivery
    db.refresh(delivery)
    assert delivery.provider_message_id == "nitrosend-test-123"
