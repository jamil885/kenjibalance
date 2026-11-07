from cryptography.fernet import Fernet
import pytest
from sqlalchemy import select

from app.models.license import License
from app.services.paddle_fulfillment import PaddleFulfillment


class FakeVerifier:
    def __init__(self, email="buyer@example.com", denied=False):
        self.email = email
        self.denied = denied
        self.calls = 0

    def verify_main_purchase(self, transaction_id):
        self.calls += 1
        if self.denied:
            raise ValueError("not a valid completed purchase")
        return transaction_id, self.email


def test_verified_purchase_creates_only_one_pending_license(db, settings):
    cfg = settings.model_copy(update={
        "license_key_pepper": "test-license-pepper-long-enough",
        "license_encryption_key": Fernet.generate_key().decode(),
    })
    verifier = FakeVerifier()
    fulfill = PaddleFulfillment(db, cfg, verifier)
    first, created = fulfill.stage_purchase("txn_valid_purchase")
    assert created is True
    assert first.provider == "paddle"
    assert first.status == "PENDING"
    assert first.base_device_limit == 2
    same, created = fulfill.stage_purchase("txn_valid_purchase")
    assert not created
    assert same.id == first.id
    assert verifier.calls == 2
    rows = db.scalars(select(License)).all()
    assert len(rows) == 1


def test_unverified_purchase_cannot_stage_license(db, settings):
    cfg = settings.model_copy(update={
        "license_key_pepper": "test-license-pepper-long-enough",
        "license_encryption_key": Fernet.generate_key().decode(),
    })
    with pytest.raises(ValueError):
        PaddleFulfillment(db, cfg, FakeVerifier(denied=True)).stage_purchase("txn_unpaid")
    assert db.scalars(select(License)).all() == []
