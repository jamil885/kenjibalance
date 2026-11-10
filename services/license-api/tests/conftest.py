import base64

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401
from app.config import Settings
from app.db.base import Base


@pytest.fixture
def private_key_b64() -> str:
    key = Ed25519PrivateKey.generate()
    raw = key.private_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PrivateFormat.Raw,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return base64.b64encode(raw).decode("ascii")


@pytest.fixture
def settings(private_key_b64: str) -> Settings:
    return Settings(
        environment="test",
        database_url="sqlite+pysqlite:///:memory:",
        email_hash_pepper="email-pepper-for-tests-1234567890",
        device_hash_pepper="device-pepper-for-tests-123456789",
        otp_pepper="otp-pepper-for-tests-1234567890123",
        signing_private_key_b64=private_key_b64,
        email_delivery="disabled",
        trial_duration_days=14,
        trial_lease_hours=6,
        otp_ttl_minutes=10,
        otp_max_attempts=5,
        otp_resend_cooldown_seconds=60,
    )


@pytest.fixture
def db() -> Session:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
