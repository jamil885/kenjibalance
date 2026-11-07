import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from app.models.license import License
from app.security.hashing import email_hash, license_key_hash
from app.services.license_crypto import LicenseKeyCipher
from app.services.paddle_issuance import create_pending_paddle_license


def test_pending_license_is_encrypted_hashed_and_not_active(db):
    encryption_key = Fernet.generate_key().decode()
    row, raw_key = create_pending_paddle_license(
        db,
        transaction_id="txn_example123",
        email="TEST@example.com",
        email_pepper="email-pepper-example",
        license_pepper="license-pepper-example",
        encryption_key=encryption_key,
    )
    db.commit()
    stored = db.scalar(select(License).where(License.id == row.id))
    assert stored.provider == "paddle"
    assert stored.status == "PENDING"
    assert stored.base_device_limit == 2
    assert stored.provider_order_id == "txn_example123"
    assert stored.email_hash == email_hash("email-pepper-example", "test@example.com")
    assert stored.license_key_hash == license_key_hash("license-pepper-example", raw_key)
    assert raw_key not in stored.provider_license_key_ciphertext
    assert LicenseKeyCipher(encryption_key).decrypt(stored.provider_license_key_ciphertext) == raw_key


def test_duplicate_transaction_rejected(db):
    args = dict(
        transaction_id="txn_example123",
        email="test@example.com",
        email_pepper="email-pepper-example",
        license_pepper="license-pepper-example",
        encryption_key=Fernet.generate_key().decode(),
    )
    create_pending_paddle_license(db, **args)
    with pytest.raises(ValueError, match="already has a license"):
        create_pending_paddle_license(db, **args)


def test_unexpected_transaction_id_rejected(db):
    with pytest.raises(ValueError, match="transaction ID"):
        create_pending_paddle_license(
            db,
            transaction_id="ntfsimevt_not_a_purchase",
            email="test@example.com",
            email_pepper="email-pepper-example",
            license_pepper="license-pepper-example",
            encryption_key=Fernet.generate_key().decode(),
        )
