from uuid import uuid4

import pytest
from cryptography.fernet import Fernet

from app.security.signing import TokenSigner
from app.services.licenses import DeviceLimitReached, LicenseInvalid, LicenseService
from app.services.paddle_issuance import create_pending_paddle_license


EMAIL = "buyer@example.com"


def service_with_pending(db, settings):
    paid = settings.model_copy(update={
        "license_key_pepper": "testing-license-pepper-12345678",
        "license_encryption_key": Fernet.generate_key().decode(),
    })
    row, key = create_pending_paddle_license(
        db, transaction_id="txn_test_paddle_activation", email=EMAIL,
        email_pepper=paid.email_hash_pepper, license_pepper=paid.license_key_pepper,
        encryption_key=paid.license_encryption_key,
    )
    db.commit()
    return LicenseService(db, paid, TokenSigner(paid.signing_private_key_b64)), row, key


def activate(service, key, digest):
    return service.activate(
        email=EMAIL, license_key=key, device_digest_value=digest,
        installation_id=uuid4(), device_name="Test PC", platform="linux",
    )


def test_pending_paddle_license_cannot_activate(db, settings):
    service, row, key = service_with_pending(db, settings)
    with pytest.raises(LicenseInvalid):
        activate(service, key, "a" * 64)


def test_active_paddle_license_two_devices_validation_and_deactivation(db, settings):
    service, row, key = service_with_pending(db, settings)
    row.status = "ACTIVE"  # Future verified-payment component will own this transition.
    db.commit()
    first = activate(service, key, "a" * 64)
    second = activate(service, key, "b" * 64)
    assert first["device_limit"] == 2
    assert second["active_devices"] == 2
    with pytest.raises(DeviceLimitReached):
        activate(service, key, "c" * 64)
    validated = service.validate(device_token=first["device_token"], device_digest_value="a" * 64)
    assert validated["device_id"] == first["device_id"]
    with pytest.raises(LicenseInvalid):
        service.validate(device_token=first["device_token"], device_digest_value="a" * 64)
    service.deactivate(device_token=validated["device_token"], device_digest_value="a" * 64)
    replacement = activate(service, key, "c" * 64)
    assert replacement["active_devices"] == 2


def test_refunded_paddle_license_rejected(db, settings):
    service, row, key = service_with_pending(db, settings)
    row.status = "ACTIVE"
    db.commit()
    first = activate(service, key, "a" * 64)
    row.status = "REFUNDED"
    db.commit()
    with pytest.raises(LicenseInvalid):
        service.validate(device_token=first["device_token"], device_digest_value="a" * 64)
    with pytest.raises(LicenseInvalid):
        activate(service, key, "b" * 64)
