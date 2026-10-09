import hashlib
import hmac
import re


_DEVICE_DIGEST_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def normalize_email(email: str) -> str:
    return email.strip().casefold()


def validate_device_digest(device_digest: str) -> str:
    value = device_digest.strip().lower()
    if not _DEVICE_DIGEST_RE.fullmatch(value):
        raise ValueError("device_digest must be a 64-character hexadecimal SHA-256 digest")
    return value


def keyed_hash(secret: str, value: str) -> bytes:
    return hmac.new(secret.encode("utf-8"), value.encode("utf-8"), hashlib.sha256).digest()


def email_hash(secret: str, email: str) -> bytes:
    return keyed_hash(secret, normalize_email(email))


def device_hash(secret: str, device_digest: str) -> bytes:
    return keyed_hash(secret, validate_device_digest(device_digest))


def otp_hash(secret: str, verification_id: str, code: str) -> bytes:
    return keyed_hash(secret, f"{verification_id}:{code}")


def license_key_hash(secret: str, license_key: str) -> bytes:
    return keyed_hash(secret, license_key.strip())


def secure_compare(left: bytes, right: bytes) -> bool:
    return hmac.compare_digest(left, right)
