from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.models.device import Device
from app.models.purchase import LicensePurchase
from app.security.signing import TokenSigner
from app.services.license_crypto import LicenseKeyCipher
from app.services.licenses import DeviceLimitReached, LicenseInvalid, LicenseService
from app.services.owner_issuance import create_owner_license


EMAIL = "dixonjamil3@gmail.com"


def owner_setup(db, settings):
    paid = settings.model_copy(update={
        "license_key_pepper": "testing-license-pepper-12345678",
        "license_encryption_key": Fernet.generate_key().decode(),
    })
    row, key = create_owner_license(
        db,
        email=EMAIL,
        email_pepper=paid.email_hash_pepper,
        license_pepper=paid.license_key_pepper,
        encryption_key=paid.license_encryption_key,
    )
    db.commit()
    service = LicenseService(db, paid, TokenSigner(paid.signing_private_key_b64))
    return service, row, key, paid


def activate(service, key, digest, *, email=EMAIL):
    return service.activate(
        email=email,
        license_key=key,
        device_digest_value=digest,
        installation_id=uuid4(),
        device_name="Owner PC",
        platform="linux",
    )


def test_owner_issuance_is_active_perpetual_and_not_a_purchase(db, settings):
    _, row, key, paid = owner_setup(db, settings)

    assert row.provider == "owner"
    assert row.provider_license_id.startswith("owner_")
    assert row.provider_order_id is None
    assert row.status == "ACTIVE"
    assert row.base_device_limit == 2
    assert row.extra_device_slots == 0
    assert row.product == "kenjibalance"
    assert LicenseKeyCipher(paid.license_encryption_key).decrypt(
        row.provider_license_key_ciphertext
    ) == key
    assert db.scalar(select(LicensePurchase.id)) is None


def test_owner_issuance_rejects_duplicate_email(db, settings):
    paid = settings.model_copy(update={
        "license_key_pepper": "testing-license-pepper-12345678",
        "license_encryption_key": Fernet.generate_key().decode(),
    })
    create_owner_license(
        db, email=EMAIL, email_pepper=paid.email_hash_pepper,
        license_pepper=paid.license_key_pepper,
        encryption_key=paid.license_encryption_key,
    )
    db.commit()

    with pytest.raises(ValueError, match="already exists"):
        create_owner_license(
            db, email=f"  {EMAIL.upper()}  ", email_pepper=paid.email_hash_pepper,
            license_pepper=paid.license_key_pepper,
            encryption_key=paid.license_encryption_key,
        )


def test_owner_license_activates_locally_and_enforces_two_devices(db, settings):
    service, row, key, paid = owner_setup(db, settings)

    first = activate(service, key, "a" * 64)
    second = activate(service, key, "b" * 64)
    assert first["device_limit"] == 2
    assert second["active_devices"] == 2
    with pytest.raises(DeviceLimitReached):
        activate(service, key, "c" * 64)

    validated = service.validate(
        device_token=first["device_token"], device_digest_value="a" * 64
    )
    assert validated["license_id"] == row.id
    assert validated["device_limit"] == 2
    with pytest.raises(LicenseInvalid):
        service.validate(
            device_token=first["device_token"], device_digest_value="a" * 64
        )

    service.deactivate(
        device_token=validated["device_token"], device_digest_value="a" * 64
    )
    replacement = activate(service, key, "c" * 64)
    assert replacement["active_devices"] == 2
    assert db.scalar(
        select(Device.id).where(Device.license_id == row.id, Device.status == "ACTIVE")
    ) is not None


def test_owner_license_rejects_wrong_email_and_unknown_key(db, settings):
    service, _, key, _ = owner_setup(db, settings)

    with pytest.raises(LicenseInvalid):
        activate(service, key, "d" * 64, email="other@example.com")
    with pytest.raises(LicenseInvalid):
        activate(service, "KB-not-a-real-key", "e" * 64)
    with pytest.raises(LicenseInvalid, match="extra-device purchases"):
        service.extra_device_checkout(email=EMAIL, license_key=key)
