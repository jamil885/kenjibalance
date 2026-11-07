"""Paddle Billing webhook signature verification (raw request body)."""
import hashlib
import hmac
import time


def verify_paddle_signature(raw_body: bytes, signature: str | None, secret: str, *, now: int | None = None, tolerance: int = 300) -> bool:
    if not signature or not secret:
        return False
    parts: dict[str, str] = {}
    for part in signature.split(";"):
        if "=" not in part:
            return False
        name, value = part.strip().split("=", 1)
        if name in parts:
            return False
        parts[name] = value
    timestamp = parts.get("ts", "")
    digest = parts.get("h1", "")
    if not timestamp.isdecimal() or len(digest) != 64:
        return False
    try:
        int(digest, 16)
    except ValueError:
        return False
    current = int(time.time()) if now is None else now
    if abs(current - int(timestamp)) > tolerance:
        return False
    signed = timestamp.encode("ascii") + b":" + raw_body
    expected = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, digest.lower())
