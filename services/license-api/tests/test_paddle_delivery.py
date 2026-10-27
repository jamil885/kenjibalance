import pytest
from cryptography.fernet import Fernet

from app.services.paddle_delivery import prepare_paddle_license_delivery, register_paddle_delivery
from app.services.paddle_issuance import create_pending_paddle_license


class FakeVerifier:
    def __init__(self, email="buyer@example.com", refund=False):
        self.email = email
        self.refund = refund

    def verify_main_purchase(self, transaction_id):
        return transaction_id, self.email

    def verify_no_refund(self, transaction_id):
        if self.refund:
            raise ValueError("refund detected")


def setup_license(db, settings):
    cfg = settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "license_key_pepper": "paddle-delivery-pepper-long-enough",
        "license_encryption_key": Fernet.generate_key().decode(),
    })
    row, key = create_pending_paddle_license(
        db, transaction_id="txn_delivery_test", email="buyer@example.com",
        email_pepper=cfg.email_hash_pepper,
        license_pepper=cfg.license_key_pepper,
        encryption_key=cfg.license_encryption_key,
    )
    row.status = "ACTIVE"
    db.commit()
    return cfg, row, key


def test_valid_preview_does_not_return_secret(db, settings):
    cfg, row, key = setup_license(db, settings)
    preview = prepare_paddle_license_delivery(
        db, cfg, FakeVerifier(), "txn_delivery_test"
    )
    assert preview.key_integrity_verified
    assert preview.recipient == "buyer@example.com"
    assert preview.device_limit == 2
    assert key not in repr(preview)


def test_refund_blocks_delivery(db, settings):
    cfg, row, _ = setup_license(db, settings)
    with pytest.raises(ValueError, match="refund"):
        prepare_paddle_license_delivery(
            db, cfg, FakeVerifier(refund=True), "txn_delivery_test"
        )


def test_wrong_email_blocks_delivery(db, settings):
    cfg, row, _ = setup_license(db, settings)
    with pytest.raises(ValueError, match="email"):
        prepare_paddle_license_delivery(
            db, cfg, FakeVerifier(email="other@example.com"), "txn_delivery_test"
        )


def test_pending_license_blocks_delivery(db, settings):
    cfg, row, _ = setup_license(db, settings)
    row.status = "PENDING"
    db.commit()
    with pytest.raises(ValueError, match="active"):
        prepare_paddle_license_delivery(
            db, cfg, FakeVerifier(), "txn_delivery_test"
        )


def test_production_preview_not_allowed(db, settings):
    cfg, row, _ = setup_license(db, settings)
    cfg = cfg.model_copy(update={"environment": "production"})
    with pytest.raises(ValueError, match="not enabled for this environment"):
        prepare_paddle_license_delivery(
            db, cfg, FakeVerifier(), "txn_delivery_test"
        )


def test_delivery_registration_is_idempotent(db, settings):
    cfg, license_row, key = setup_license(db, settings)
    first, created = register_paddle_delivery(
        db, cfg, FakeVerifier(), "txn_delivery_test"
    )
    assert created
    assert first.license_id == license_row.id
    assert first.status == "PREPARED"
    assert first.provider_message_id is None
    assert first.sent_at is None
    assert key not in repr(first)

    again, created = register_paddle_delivery(
        db, cfg, FakeVerifier(), "txn_delivery_test"
    )
    assert not created
    assert again.id == first.id


def test_prepared_delivery_never_resets_sent_status(db, settings):
    cfg, _, _ = setup_license(db, settings)
    first, _ = register_paddle_delivery(
        db, cfg, FakeVerifier(), "txn_delivery_test"
    )
    first.status = "SENT"
    first.provider_message_id = "resend_msg_test"
    db.commit()

    again, created = register_paddle_delivery(
        db, cfg, FakeVerifier(), "txn_delivery_test"
    )
    assert not created
    assert again.status == "SENT"
    assert again.provider_message_id == "resend_msg_test"


def test_refunded_purchase_cannot_register_delivery(db, settings):
    cfg, _, _ = setup_license(db, settings)
    with pytest.raises(ValueError, match="refund"):
        register_paddle_delivery(
            db, cfg, FakeVerifier(refund=True), "txn_delivery_test"
        )
