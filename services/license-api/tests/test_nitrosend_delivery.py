from cryptography.fernet import Fernet
import pytest

from app.services.paddle_issuance import create_pending_paddle_license
from app.services.paddle_delivery import register_paddle_delivery
from app.services.paddle_send import send_prepared_paddle_license


class VerifiedPaddle:
    def verify_main_purchase(self, transaction_id):
        return transaction_id, "buyer@example.com"

    def verify_no_refund(self, transaction_id):
        return None


class NitrosendMock:
    def __init__(self):
        self.sent = []

    def send(self, *, payload, delivery_id):
        self.sent.append((payload, delivery_id))
        return "nitrosend_test_message"


def prepare(db, settings):
    cfg = settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "email_delivery": "nitrosend",
        "nitrosend_api_key": "test-nitrosend-key",
        "nitrosend_from": "hello@kenjinexa.nitrosend.net",
        "license_key_pepper": "test-nitrosend-pepper-very-long",
        "license_encryption_key": Fernet.generate_key().decode(),
    })
    row, key = create_pending_paddle_license(
        db,
        transaction_id="txn_nitrosend_mock",
        email="buyer@example.com",
        email_pepper=cfg.email_hash_pepper,
        license_pepper=cfg.license_key_pepper,
        encryption_key=cfg.license_encryption_key,
    )
    row.status = "ACTIVE"
    db.commit()
    delivery, _ = register_paddle_delivery(db, cfg, VerifiedPaddle(), "txn_nitrosend_mock")
    return cfg, delivery, key


def test_nitrosend_send_and_idempotent_retry(db, settings):
    cfg, delivery, key = prepare(db, settings)
    mock = NitrosendMock()
    assert send_prepared_paddle_license(
        db, cfg, VerifiedPaddle(), mock, "txn_nitrosend_mock"
    ) == ("SENT", True)
    db.refresh(delivery)
    assert delivery.provider_message_id == "nitrosend_test_message"
    assert mock.sent[0][0]["channel"] == "email"
    assert mock.sent[0][0]["to"] == "buyer@example.com"
    assert mock.sent[0][0]["from"] == "hello@kenjinexa.nitrosend.net"
    assert key in mock.sent[0][0]["body"]
    assert send_prepared_paddle_license(
        db, cfg, VerifiedPaddle(), mock, "txn_nitrosend_mock"
    ) == ("SENT", False)
    assert len(mock.sent) == 1


def test_nitrosend_missing_sender_does_not_change_delivery(db, settings):
    cfg, delivery, _ = prepare(db, settings)
    cfg = cfg.model_copy(update={"nitrosend_from": ""})
    with pytest.raises(ValueError, match="sender"):
        send_prepared_paddle_license(
            db, cfg, VerifiedPaddle(), NitrosendMock(), "txn_nitrosend_mock"
        )
    db.refresh(delivery)
    assert delivery.status == "PREPARED"
