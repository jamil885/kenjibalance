from uuid import uuid4

from cryptography.fernet import Fernet

from app.security.signing import TokenSigner
from app.services.license_management import LicenseManagementService
from app.services.licenses import LicenseService
from app.services.paddle_issuance import create_pending_paddle_license


class FakeEmail:
    def __init__(self):
        self.code = None

    def send_license_management_code(self, recipient, code):
        self.code = code


class FailIfLemonCalled:
    def deactivate(self, *args, **kwargs):
        raise AssertionError("Paddle license must not call Lemon Squeezy")


def test_paddle_management_deactivate_frees_device_slot(db, settings):
    paid = settings.model_copy(update={
        "license_key_pepper": "license-pepper-for-paddle-test-123456",
        "license_encryption_key": Fernet.generate_key().decode(),
    })
    email = "buyer@example.com"
    row, key = create_pending_paddle_license(
        db, transaction_id="txn_paddle_management_test", email=email,
        email_pepper=paid.email_hash_pepper,
        license_pepper=paid.license_key_pepper,
        encryption_key=paid.license_encryption_key,
    )
    row.status = "ACTIVE"  # Only test setup; not an API exposed to callers.
    db.commit()
    signer = TokenSigner(paid.signing_private_key_b64)
    licensing = LicenseService(db, paid, signer, client=FailIfLemonCalled())
    activation = licensing.activate(
        email=email, license_key=key, device_digest_value="a" * 64,
        installation_id=uuid4(), device_name="Laptop", platform="linux",
    )
    sender = FakeEmail()
    management = LicenseManagementService(db, paid, signer, sender, client=FailIfLemonCalled())
    verification_id, _ = management.request_code(
        email=email, license_key=key, device_digest_value="b" * 64,
    )
    session, _ = management.verify_code(
        verification_id=verification_id, email=email,
        device_digest_value="b" * 64, code=sender.code,
    )
    devices = management.list_devices(session=session, device_digest_value="b" * 64)
    assert len(devices) == 1
    assert devices[0].id == activation["device_id"]
    remaining = management.deactivate_device(
        session=session, device_digest_value="b" * 64,
        device_id=activation["device_id"],
    )
    assert remaining == []
    reused = licensing.activate(
        email=email, license_key=key, device_digest_value="c" * 64,
        installation_id=uuid4(), device_name="Replacement", platform="linux",
    )
    assert reused["active_devices"] == 1
