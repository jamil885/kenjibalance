"""Refund reversal unit tests; no Paddle API or payment traffic."""
from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.models.license import License
from app.models.device import Device
from app.models.purchase import LicensePurchase
from app.services.paddle_refund import revoke_verified_paddle_purchase


def license_row(db, txn="txn_base_refund"):
    now = datetime.now(UTC)
    row = License(id=uuid4(), provider="paddle",
        provider_license_id=txn, provider_order_id=txn,
        provider_license_key_ciphertext="encrypted",
        license_key_hash=b"a"*32, email_hash=b"b"*32,
        product="kenjibalance", generation=1,
        base_device_limit=2, extra_device_slots=1, status="ACTIVE",
        created_at=now, updated_at=now)
    db.add(row)
    db.commit()
    return row


def device_row(db, license_id, name):
    now = datetime.now(UTC)
    row = Device(id=uuid4(), license_id=license_id,
        device_hash=uuid4().bytes + uuid4().bytes,
        installation_id=uuid4(), device_name=name, platform="linux",
        device_token_hash=uuid4().bytes + uuid4().bytes,
        status="ACTIVE", activated_at=now, last_seen_at=now)
    db.add(row)
    db.commit()
    return row


def test_base_refund_revokes_license_and_devices(db):
    row = license_row(db)
    device = device_row(db, row.id, "laptop")
    assert revoke_verified_paddle_purchase(db, row.provider_order_id) == "LICENSE_REVOKED"
    db.refresh(row)
    db.refresh(device)
    assert row.status == "REFUNDED"
    assert device.status == "REVOKED"
    assert device.deactivated_at is not None
    assert revoke_verified_paddle_purchase(db, row.provider_order_id) == "ALREADY_REVOKED"


def test_extra_device_refund_reduces_limit_once(db):
    row = license_row(db)
    devices = [device_row(db, row.id, str(i)) for i in range(3)]
    purchase = LicensePurchase(
        id=uuid4(), license_id=row.id, provider_order_id="txn_extra_refund",
        provider_variant_id="pri_extra", type="EXTRA_DEVICE", quantity=1,
        amount_minor=5000, currency="USD", status="COMPLETED",
        created_at=datetime.now(UTC),
    )
    db.add(purchase)
    db.commit()
    assert revoke_verified_paddle_purchase(db, "txn_extra_refund") == "EXTRA_DEVICE_REVOKED"
    db.refresh(row)
    db.refresh(purchase)
    for device in devices:
        db.refresh(device)
    assert row.effective_device_limit == 2
    assert purchase.status == "REFUNDED"
    assert sum(device.status == "ACTIVE" for device in devices) == 2
    assert revoke_verified_paddle_purchase(db, "txn_extra_refund") == "ALREADY_REVOKED"
    db.refresh(row)
    assert row.effective_device_limit == 2


def test_unknown_transaction_does_not_mutate(db):
    row = license_row(db)
    with pytest.raises(ValueError, match="not been fulfilled"):
        revoke_verified_paddle_purchase(db, "txn_unknown_refund")
    db.rollback()
    db.refresh(row)
    assert row.status == "ACTIVE"


def test_malformed_transaction_is_rejected(db):
    with pytest.raises(ValueError, match="invalid"):
        revoke_verified_paddle_purchase(db, "wrong_id")
