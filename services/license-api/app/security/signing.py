import base64
import json
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey


class InvalidSignedToken(ValueError):
    pass


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _canonical_json(payload: dict[str, Any]) -> bytes:
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


class TokenSigner:
    def __init__(self, private_key_b64: str):
        try:
            raw = base64.b64decode(private_key_b64, validate=True)
            self._private_key = Ed25519PrivateKey.from_private_bytes(raw)
        except Exception as exc:  # pragma: no cover - backend error is not part of the contract
            raise ValueError(
                "SIGNING_PRIVATE_KEY_B64 must contain a base64-encoded 32-byte Ed25519 key"
            ) from exc

    @property
    def public_key_b64(self) -> str:
        raw = self._private_key.public_key().public_bytes(
            encoding=serialization.Encoding.Raw,
            format=serialization.PublicFormat.Raw,
        )
        return base64.b64encode(raw).decode("ascii")

    def sign(self, payload: dict[str, Any]) -> str:
        body = _canonical_json(payload)
        signature = self._private_key.sign(body)
        return f"kb1.{_b64url_encode(body)}.{_b64url_encode(signature)}"

    def verify(self, token: str) -> dict[str, Any]:
        try:
            prefix, payload_encoded, signature_encoded = token.split(".", 2)
            if prefix != "kb1":
                raise InvalidSignedToken("unsupported token version")
            body = _b64url_decode(payload_encoded)
            signature = _b64url_decode(signature_encoded)
            self._private_key.public_key().verify(signature, body)
            payload = json.loads(body.decode("utf-8"))
        except (ValueError, json.JSONDecodeError, InvalidSignature) as exc:
            raise InvalidSignedToken("invalid signed token") from exc
        if not isinstance(payload, dict):
            raise InvalidSignedToken("signed payload must be an object")
        return payload


def verify_with_public_key(token: str, public_key_b64: str) -> dict[str, Any]:
    try:
        raw_public = base64.b64decode(public_key_b64, validate=True)
        public_key = Ed25519PublicKey.from_public_bytes(raw_public)
        prefix, payload_encoded, signature_encoded = token.split(".", 2)
        if prefix != "kb1":
            raise InvalidSignedToken("unsupported token version")
        body = _b64url_decode(payload_encoded)
        public_key.verify(_b64url_decode(signature_encoded), body)
        payload = json.loads(body.decode("utf-8"))
    except (ValueError, json.JSONDecodeError, InvalidSignature) as exc:
        raise InvalidSignedToken("invalid signed token") from exc
    if not isinstance(payload, dict):
        raise InvalidSignedToken("signed payload must be an object")
    return payload
