from cryptography.fernet import Fernet

from app.services.license_crypto import LicenseKeyCipher


def test_license_key_cipher_roundtrip() -> None:
    cipher = LicenseKeyCipher(Fernet.generate_key().decode("ascii"))
    encrypted = cipher.encrypt("KENJI-TEST-KEY")
    assert encrypted != "KENJI-TEST-KEY"
    assert cipher.decrypt(encrypted) == "KENJI-TEST-KEY"
