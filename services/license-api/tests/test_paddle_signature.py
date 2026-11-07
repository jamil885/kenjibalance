import hashlib
import hmac
import json

from app.security.paddle import verify_paddle_signature


def make_signature(body: bytes, secret: str, timestamp: int) -> str:
    message = str(timestamp).encode() + b":" + body
    digest = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    return f"ts={timestamp};h1={digest}"


def test_valid_signature():
    body = json.dumps({"event_type": "transaction.completed"}).encode()
    signature = make_signature(body, "secret", 1000)
    assert verify_paddle_signature(body, signature, "secret", now=1000)


def test_body_tampering_rejected():
    body = b'{"event_type":"transaction.completed"}'
    signature = make_signature(body, "secret", 1000)
    assert not verify_paddle_signature(body + b" ", signature, "secret", now=1000)


def test_stale_or_future_signature_rejected():
    body = b"{}"
    signature = make_signature(body, "secret", 1000)
    assert not verify_paddle_signature(body, signature, "secret", now=1301)
    assert not verify_paddle_signature(body, signature, "secret", now=699)


def test_invalid_headers_rejected():
    assert not verify_paddle_signature(b"{}", None, "secret", now=1000)
    assert not verify_paddle_signature(b"{}", "ts=abc;h1=123", "secret", now=1000)
    assert not verify_paddle_signature(b"{}", "ts=1000;h1=ffff;h1=ffff", "secret", now=1000)
