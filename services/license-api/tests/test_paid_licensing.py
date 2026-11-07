from datetime import UTC, datetime
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models.device import Device
from app.models.license import License
from app.security.hashing import device_hash, email_hash, license_key_hash
from app.security.signing import TokenSigner
from app.services.license_crypto import LicenseKeyCipher
from app.services.license_management import LicenseManagementService
from app.services.licenses import DeviceLimitReached, LicenseService


KEY = "KENJI-TEST-LICENSE"
EMAIL = "buyer@example.com"
DEVICE_A = "a" * 64
DEVICE_B = "b" * 64
DEVICE_C = "c" * 64


class FakeEmail:
    def __init__(self) -> None:
        self.management_codes: list[str] = []

    def send_trial_code(self, recipient: str, code: str) -> None:
        pass

    def send_license_management_code(self, recipient: str, code: str) -> None:
        self.management_codes.append(code)


class FakeLemon:
    def __init__(self) -> None:
        self.activation_limit_updates: list[tuple[str, int]] = []
        self.disabled_updates: list[tuple[str, bool]] = []

    def update_activation_limit(self, provider_license_id: str, limit: int) -> None:
        self.activation_limit_updates.append((provider_license_id, limit))

    def set_license_disabled(self, provider_license_id: str, disabled: bool) -> None:
        self.disabled_updates.append((provider_license_id, disabled))


def paid_settings(settings: Settings) -> Settings:
    return settings.model_copy(
        update={
            "license_key_pepper": "license-key-pepper-for-tests-123456789",
            "license_encryption_key": Fernet.generate_key().decode("ascii"),
            "lemonsqueezy_store_id": 1,
            "lemonsqueezy_product_id": 2,
            "lemonsqueezy_variant_id": 3,
            "lemonsqueezy_extra_device_variant_id": 4,
            "extra_device_price_minor": 5000,
        }
    )


def add_license(db: Session, settings: Settings) -> License:
    cipher = LicenseKeyCipher(settings.license_encryption_key or "")
    now = datetime.now(UTC)
    row = License(
        provider="lemonsqueezy",
        provider_license_id="99",
        provider_order_id="base-order-1",
        provider_license_key_ciphertext=cipher.encrypt(KEY),
        license_key_hash=license_key_hash(settings.license_key_pepper or "", KEY),
        email_hash=email_hash(settings.email_hash_pepper, EMAIL),
        product="kenjibalance",
        generation=1,
        base_device_limit=2,
        extra_device_slots=0,
        status="ACTIVE",
        created_at=now,
        updated_at=now,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def add_device(db: Session, settings: Settings, license_row: License, digest: str, name: str) -> Device:
    now = datetime.now(UTC)
    row = Device(
        license_id=license_row.id,
        device_hash=device_hash(settings.device_hash_pepper, digest),
        installation_id=uuid4(),
        provider_instance_id=str(uuid4()),
        device_name=name,
        platform="linux",
        device_token_hash=bytes.fromhex(digest),
        status="ACTIVE",
        activated_at=now,
        last_seen_at=now,
        deactivated_at=None,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def test_third_device_is_blocked_before_provider_activation(
    db: Session,
    settings: Settings,
) -> None:
    paid = paid_settings(settings)
    license_row = add_license(db, paid)
    add_device(db, paid, license_row, DEVICE_A, "Desktop")
    add_device(db, paid, license_row, DEVICE_B, "Laptop")

    service = LicenseService(
        db,
        paid,
        TokenSigner(paid.signing_private_key_b64),
        client=FakeLemon(),
    )
    with pytest.raises(DeviceLimitReached) as exc:
        service.activate(
            email=EMAIL,
            license_key=KEY,
            device_digest_value=DEVICE_C,
            installation_id=uuid4(),
            device_name="Third PC",
            platform="linux",
        )

    assert exc.value.data["active"] == 2
    assert exc.value.data["limit"] == 2
    assert len(exc.value.data["devices"]) == 2


def test_management_otp_authorizes_device_listing(
    db: Session,
    settings: Settings,
) -> None:
    paid = paid_settings(settings)
    license_row = add_license(db, paid)
    device = add_device(db, paid, license_row, DEVICE_A, "Desktop")
    sender = FakeEmail()
    service = LicenseManagementService(
        db,
        paid,
        TokenSigner(paid.signing_private_key_b64),
        sender,
        client=FakeLemon(),
    )

    verification_id, _ = service.request_code(
        email=EMAIL,
        license_key=KEY,
        device_digest_value=DEVICE_C,
    )
    session, _ = service.verify_code(
        verification_id=verification_id,
        email=EMAIL,
        device_digest_value=DEVICE_C,
        code=sender.management_codes[-1],
    )
    devices = service.list_devices(session=session, device_digest_value=DEVICE_C)

    assert [row.id for row in devices] == [device.id]


def test_extra_device_webhook_is_idempotent(
    db: Session,
    settings: Settings,
) -> None:
    paid = paid_settings(settings)
    license_row = add_license(db, paid)
    lemon = FakeLemon()
    service = LicenseService(
        db,
        paid,
        TokenSigner(paid.signing_private_key_b64),
        client=lemon,
    )
    payload = {
        "meta": {
            "custom_data": {
                "purpose": "extra_device",
                "license_id": str(license_row.id),
                "quantity": 1,
            }
        },
        "data": {
            "id": "order-123",
            "attributes": {
                "status": "paid",
                "store_id": 1,
                "currency": "USD",
                "test_mode": True,
                "first_order_item": {"variant_id": 4, "price": 5000, "test_mode": True},
            },
        },
    }

    service.process_extra_device_order(payload)
    service.process_extra_device_order(payload)
    db.refresh(license_row)

    assert license_row.extra_device_slots == 1
    assert license_row.effective_device_limit == 3
    assert lemon.activation_limit_updates == [("99", 3)]


def test_full_refund_of_extra_device_reverts_slot_once(
    db: Session,
    settings: Settings,
) -> None:
    paid = paid_settings(settings)
    license_row = add_license(db, paid)
    lemon = FakeLemon()
    service = LicenseService(
        db,
        paid,
        TokenSigner(paid.signing_private_key_b64),
        client=lemon,
    )
    purchase_payload = {
        "meta": {
            "custom_data": {
                "purpose": "extra_device",
                "license_id": str(license_row.id),
                "quantity": 1,
            }
        },
        "data": {
            "id": "extra-order-1",
            "attributes": {
                "status": "paid",
                "store_id": 1,
                "currency": "USD",
                "test_mode": True,
                "first_order_item": {
                    "variant_id": 4,
                    "price": 5000,
                    "test_mode": True,
                },
            },
        },
    }
    service.process_extra_device_order(purchase_payload)
    db.refresh(license_row)
    assert license_row.extra_device_slots == 1

    refund_payload = {
        "meta": {"event_name": "order_refunded"},
        "data": {
            "id": "extra-order-1",
            "attributes": {
                "status": "refunded",
                "refunded": True,
                "store_id": 1,
                "test_mode": True,
            },
        },
    }
    service.process_order_refund(refund_payload)
    service.process_order_refund(refund_payload)
    db.refresh(license_row)

    assert license_row.extra_device_slots == 0
    assert license_row.effective_device_limit == 2
    assert lemon.activation_limit_updates == [("99", 3), ("99", 2)]


def test_full_base_refund_revokes_local_license(
    db: Session,
    settings: Settings,
) -> None:
    paid = paid_settings(settings)
    license_row = add_license(db, paid)
    add_device(db, paid, license_row, DEVICE_A, "Desktop")
    lemon = FakeLemon()
    service = LicenseService(
        db,
        paid,
        TokenSigner(paid.signing_private_key_b64),
        client=lemon,
    )
    refund_payload = {
        "meta": {"event_name": "order_refunded"},
        "data": {
            "id": "base-order-1",
            "attributes": {
                "status": "refunded",
                "refunded": True,
                "store_id": 1,
                "test_mode": True,
            },
        },
    }

    service.process_order_refund(refund_payload)
    db.refresh(license_row)

    assert license_row.status == "REFUNDED"
    assert lemon.disabled_updates == [("99", True)]
    active = db.scalars(
        select(Device).where(
            Device.license_id == license_row.id,
            Device.status == "ACTIVE",
        )
    ).all()
    assert active == []
