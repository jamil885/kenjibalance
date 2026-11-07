"""No payment calls: local grant logic with mocked Paddle verification."""
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.license import License
from app.models.purchase import LicensePurchase
from app.security.hashing import email_hash
from app.services.paddle_extra_device import apply_verified_extra_device


class VerifiedPaddle:
    def __init__(self, license_id, *, email="buyer@example.com", refunded=False):
        self.license_id = str(license_id)
        self.email = email
        self.refunded = refunded

    def verify_extra_device_purchase(self, transaction_id):
        return transaction_id, self.email, self.license_id

    def verify_no_refund(self, transaction_id):
        if self.refunded:
            raise ValueError("purchase has a refund")


def test_extra_device_is_granted_only_once(settings, db):
    cfg = settings.model_copy(update={
        "environment": "development", "paddle_sandbox": True,
        "paddle_extra_device_price_id": "pri_extra_device_test",
    })
    now = datetime.now(UTC)
    row = License(
        id=uuid4(), provider="paddle", provider_license_id="txn_base_1",
        provider_order_id="txn_base_1", provider_license_key_ciphertext="encrypted",
        license_key_hash=b"x" * 32,
        email_hash=email_hash(cfg.email_hash_pepper, "buyer@example.com"),
        product="kenjibalance", generation=1, base_device_limit=2,
        extra_device_slots=0, status="ACTIVE", created_at=now, updated_at=now,
    )
    db.add(row)
    db.commit()
    verifier = VerifiedPaddle(row.id)
    assert apply_verified_extra_device(db, cfg, verifier, "txn_extra_1") == (3, True)
    assert apply_verified_extra_device(db, cfg, verifier, "txn_extra_1") == (3, False)
    assert db.get(License, row.id).extra_device_slots == 1
    assert len(list(db.scalars(select(LicensePurchase)))) == 1


@pytest.mark.parametrize("email,refunded", [
    ("other@example.com", False),
    ("buyer@example.com", True),
])
def test_reject_wrong_buyer_or_refund(settings, db, email, refunded):
    cfg = settings.model_copy(update={"environment": "development", "paddle_sandbox": True})
    now = datetime.now(UTC)
    row = License(
        id=uuid4(), provider="paddle", provider_license_id="txn_base_2",
        provider_order_id="txn_base_2", provider_license_key_ciphertext="encrypted",
        license_key_hash=b"y" * 32,
        email_hash=email_hash(cfg.email_hash_pepper, "buyer@example.com"),
        product="kenjibalance", generation=1, base_device_limit=2,
        extra_device_slots=0, status="ACTIVE", created_at=now, updated_at=now,
    )
    db.add(row)
    db.commit()
    with pytest.raises(ValueError):
        apply_verified_extra_device(db, cfg, VerifiedPaddle(row.id, email=email, refunded=refunded), "txn_extra_2")
    assert db.get(License, row.id).extra_device_slots == 0
    assert list(db.scalars(select(LicensePurchase))) == []
