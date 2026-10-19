import pytest

from app.security.hashing import device_hash, email_hash, normalize_email, validate_device_digest


def test_email_is_normalized_before_hashing() -> None:
    assert normalize_email("  User@Example.COM ") == "user@example.com"
    assert email_hash("secret", "User@Example.COM") == email_hash("secret", "user@example.com")


def test_device_digest_requires_sha256_hex() -> None:
    digest = "a" * 64
    assert validate_device_digest(digest.upper()) == digest
    with pytest.raises(ValueError):
        validate_device_digest("not-a-digest")


def test_device_hash_is_keyed() -> None:
    digest = "b" * 64
    assert device_hash("pepper-a", digest) != device_hash("pepper-b", digest)
