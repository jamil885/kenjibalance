from datetime import UTC, datetime

import pytest
from cryptography.fernet import Fernet

from app.services.paddle_issuance import create_pending_paddle_license
from app.services.paddle_activation import activate_verified_paddle_license


class FakeVerifier:
    def __init__(self, refunded=False, email="buyer@example.com"):
        self.refunded, self.email = refunded, email

    def verify_main_purchase(self, transaction_id):
        return transaction_id, self.email

    def verify_no_refund(self, transaction_id):
        if self.refunded:
            raise ValueError("refund exists")


def staged(db, settings):
    cfg = settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "license_key_pepper": "paddle-activation-test-pepper-1234",
        "license_encryption_key": Fernet.generate_key().decode(),
    })
    row, _ = create_pending_paddle_license(
        db, transaction_id="txn_activation_test",
        email="buyer@example.com", email_pepper=cfg.email_hash_pepper,
        license_pepper=cfg.license_key_pepper,
        encryption_key=cfg.license_encryption_key,
    )
    db.commit()
    return cfg, row


def test_activate_staged_license_and_retry(db, settings):
    cfg, row = staged(db, settings)
    activated, changed = activate_verified_paddle_license(
        db, cfg, FakeVerifier(), "txn_activation_test"
    )
    assert changed and activated.status == "ACTIVE"
    repeated, changed = activate_verified_paddle_license(
        db, cfg, FakeVerifier(), "txn_activation_test"
    )
    assert not changed and repeated.id == row.id


def test_refunded_purchase_cannot_activate(db, settings):
    cfg, row = staged(db, settings)
    with pytest.raises(ValueError, match="refund"):
        activate_verified_paddle_license(db, cfg, FakeVerifier(refunded=True), "txn_activation_test")
    db.refresh(row)
    assert row.status == "PENDING"


def test_other_email_cannot_activate(db, settings):
    cfg, row = staged(db, settings)
    with pytest.raises(ValueError, match="email"):
        activate_verified_paddle_license(
            db, cfg, FakeVerifier(email="other@example.com"), "txn_activation_test"
        )
    db.refresh(row)
    assert row.status == "PENDING"


def test_refunded_license_cannot_be_resurrected(db, settings):
    cfg, row = staged(db, settings)
    row.status = "REFUNDED"
    db.commit()
    with pytest.raises(ValueError, match="state"):
        activate_verified_paddle_license(db, cfg, FakeVerifier(), "txn_activation_test")


def test_production_activation_is_rejected(db, settings):
    cfg, row = staged(db, settings)
    cfg = cfg.model_copy(update={"environment": "production"})
    with pytest.raises(ValueError, match="not enabled for this environment"):
        activate_verified_paddle_license(db, cfg, FakeVerifier(), "txn_activation_test")
