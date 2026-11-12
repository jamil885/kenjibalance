"""Safely issue the permanent internal owner license.

Run:
    python -m app.scripts.issue_owner_license

This command is intentionally not exposed through HTTP.
It never creates a Paddle purchase or sends an email.
"""

from getpass import getpass
import hmac
import sys

from sqlalchemy.engine import make_url


EXPECTED_HOST = "ep-holy-cell-b7mvtylw.c-13.us-east-1.aws.neon.tech"
EXPECTED_DATABASE = "neondb"
EXPECTED_EMAIL = "dixonjamil3@gmail.com"
CONFIRMATION = "EMITIR LICENCIA OWNER KENJIBALANCE"
ALLOWED_SSLMODES = {"require", "verify-ca", "verify-full"}


def validate_target(settings) -> None:
    """Fail closed unless every production identity and transport check matches."""
    if settings.environment != "production":
        raise ValueError("Owner issuance requires ENVIRONMENT=production")

    if settings.licensing_provider != "paddle":
        raise ValueError("Unexpected licensing provider")

    url = make_url(settings.database_url)
    host = (url.host or "").lower()

    if not url.drivername.startswith("postgresql"):
        raise ValueError("Database must use PostgreSQL")

    if host != EXPECTED_HOST:
        raise ValueError("Database hostname does not match approved production")

    if url.database != EXPECTED_DATABASE:
        raise ValueError("Database name does not match approved production")

    sslmode = url.query.get("sslmode")
    if not isinstance(sslmode, str) or sslmode.lower() not in ALLOWED_SSLMODES:
        raise ValueError(
            "Database connection must explicitly require SSL "
            "(sslmode=require, verify-ca, or verify-full)"
        )

    if not settings.email_hash_pepper or not settings.license_key_pepper:
        raise ValueError("Owner license hash settings are required")

    if not settings.license_encryption_key:
        raise ValueError("Owner license encryption setting is required")


def main() -> int:
    # Import settings only. Do not import the DB session before validation.
    from app.config import get_settings

    settings = get_settings()
    validate_target(settings)

    email = EXPECTED_EMAIL

    print("KenjiBalance permanent owner license issuance")
    print(f"Approved database: {EXPECTED_DATABASE}")
    print(f"Approved Neon host: {EXPECTED_HOST}")
    print("Database transport: SSL required")
    print(f"Owner email: {email}")
    print("License: ACTIVE, perpetual, maximum 2 devices")
    print("Provider: owner (no Paddle purchase)")
    print("Email delivery: disabled by this command")
    print()

    confirmation = getpass(
        f'Type "{CONFIRMATION}" to continue: '
    )

    if not hmac.compare_digest(confirmation, CONFIRMATION):
        print("Confirmation did not match. No changes made.")
        return 1

    # Import the DB session only after all identity checks and confirmation.
    from app.db.session import SessionLocal
    from app.services.owner_issuance import create_owner_license

    db = SessionLocal()

    try:
        row, raw_key = create_owner_license(
            db,
            email=email,
            email_pepper=settings.email_hash_pepper,
            license_pepper=settings.license_key_pepper,
            encryption_key=settings.license_encryption_key,
        )

        db.commit()

    except Exception:
        db.rollback()
        raise

    finally:
        db.close()

    print()
    print("OWNER LICENSE CREATED SUCCESSFULLY")
    print(f"License ID: {row.id}")
    print(f"Email: {email}")
    print("Status: ACTIVE")
    print("Duration: perpetual")
    print("Device limit: 2")
    print()
    print("LICENSE KEY (save it securely; it will not be shown again):")
    print(raw_key)

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception:
        print(
            "Owner issuance aborted. Check the configuration without "
            "sharing secrets or connection details.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None
