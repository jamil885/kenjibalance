import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.models.license import License
from app.models.license_delivery import LicenseDelivery
from app.services.paddle_auto_worker import run_once
from app.services.paddle_pipeline import prepare_verified_purchase


class Verifier:
    def verify_main_purchase(self, transaction_id):
        return transaction_id, "buyer@example.com"

    def verify_no_refund(self, transaction_id):
        return None


class Sender:
    def __init__(self):
        self.calls = []

    def send(self, *, payload, delivery_id):
        self.calls.append(payload)
        return "nitrosend_test_msg"


def config(settings):
    return settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "database_url": "postgresql+psycopg://localhost/kenjibalance_paddle_test",
        "email_delivery": "nitrosend",
        "nitrosend_from": "hello@kenjinexa.nitrosend.net",
        "license_key_pepper": "auto-worker-key-pepper-for-tests",
        "license_encryption_key": Fernet.generate_key().decode(),
    })


def test_preview_does_not_modify_or_send(db, settings):
    cfg = config(settings)
    assert run_once(db, cfg) == {
        "queued": 0, "ready": 0, "processed": 0, "sent": 0,
    }
    assert db.scalars(select(License)).all() == []


def test_email_mode_requires_explicit_execute(db, settings):
    with pytest.raises(ValueError, match="requires --execute"):
        run_once(db, config(settings), send_emails=True)


def test_execute_without_email_does_not_send(db, settings):
    cfg = config(settings)
    verifier, sender = Verifier(), Sender()
    assert run_once(db, cfg, verifier, sender, execute=True)["sent"] == 0
    assert sender.calls == []


def test_explicit_delivery_sends_only_processed_purchases_once(db, settings):
    cfg = config(settings)
    verifier, sender = Verifier(), Sender()
    # Prepare a purchase with no processed webhook: never dispatch.
    prepare_verified_purchase(db, cfg, verifier, "txn_not_qualified")
    assert run_once(db, cfg, verifier, sender, execute=True, send_emails=True)["sent"] == 0
    assert db.scalar(select(LicenseDelivery)).status == "PREPARED"
    assert sender.calls == []


def test_no_production_access(db, settings):
    with pytest.raises(ValueError):
        run_once(db, settings)
