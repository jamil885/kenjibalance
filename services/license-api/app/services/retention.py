"""Conservative OTP retention; does not touch licenses, trials or purchases."""
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models.email_verification import EmailVerification
from app.models.license_management import LicenseManagementVerification


VERIFICATION_GRACE_PERIOD = timedelta(hours=24)


def cleanup_expired_verifications(
    db: Session, *, now: datetime | None = None, apply: bool = False
) -> dict[str, int]:
    """Count or remove OTP records expired for at least 24 hours.

    Dry-run by default. Does not delete records with a future expiry,
    regardless of whether verification succeeded. Callers must schedule this
    explicitly; no deletion occurs during ordinary API requests.
    """
    now = now or datetime.now(UTC)
    if now.tzinfo is None:
        raise ValueError("now must be timezone-aware")
    cutoff = now - VERIFICATION_GRACE_PERIOD
    tables = {
        "email_verifications": EmailVerification,
        "license_management_verifications": LicenseManagementVerification,
    }
    results: dict[str, int] = {}
    for name, model in tables.items():
        predicate = model.expires_at < cutoff
        count = db.scalar(select(func.count()).select_from(model).where(predicate))
        results[name] = int(count or 0)
        if apply and results[name]:
            db.execute(delete(model).where(predicate))
    if apply:
        db.commit()
    return results
