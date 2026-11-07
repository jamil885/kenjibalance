from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import select

from app.models.email_verification import EmailVerification
from app.services.retention import cleanup_expired_verifications


def make_verification(expiry: datetime) -> EmailVerification:
    return EmailVerification(
        id=uuid4(),
        email_hash=b"e" * 32,
        device_hash=b"d" * 32,
        otp_hash=b"o" * 32,
        attempts=0,
        expires_at=expiry,
        created_at=expiry - timedelta(minutes=10),
    )


def test_dry_run_does_not_delete(db):
    now = datetime(2026, 10, 19, tzinfo=UTC)
    expired = make_verification(now - timedelta(hours=25))
    db.add(expired)
    db.commit()
    result = cleanup_expired_verifications(db, now=now)
    assert result["email_verifications"] == 1
    assert db.get(EmailVerification, expired.id) is not None


def test_apply_deletes_only_beyond_grace_period(db):
    now = datetime(2026, 10, 19, tzinfo=UTC)
    old = make_verification(now - timedelta(hours=25))
    recent = make_verification(now - timedelta(hours=23))
    future = make_verification(now + timedelta(minutes=5))
    db.add_all([old, recent, future])
    db.commit()
    result = cleanup_expired_verifications(db, now=now, apply=True)
    assert result["email_verifications"] == 1
    ids = set(db.scalars(select(EmailVerification.id)))
    assert old.id not in ids
    assert recent.id in ids
    assert future.id in ids
