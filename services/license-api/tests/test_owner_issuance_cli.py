from types import SimpleNamespace

import pytest

from app.scripts.issue_owner_license import (
    EXPECTED_DATABASE,
    EXPECTED_HOST,
    validate_target,
)


def valid_settings(sslmode="require"):
    return SimpleNamespace(
        environment="production",
        licensing_provider="paddle",
        database_url=(
            f"postgresql://user:password@{EXPECTED_HOST}/{EXPECTED_DATABASE}"
            f"?sslmode={sslmode}"
        ),
        email_hash_pepper="test-email-pepper",
        license_key_pepper="test-license-pepper",
        license_encryption_key="test-encryption-key",
    )


def test_accepts_only_approved_production_target():
    validate_target(valid_settings())


@pytest.mark.parametrize("sslmode", ["verify-ca", "verify-full"])
def test_accepts_strict_ssl_verification_modes(sslmode):
    validate_target(valid_settings(sslmode=sslmode))


def test_rejects_missing_sslmode():
    settings = valid_settings()
    settings.database_url = (
        f"postgresql://user:password@{EXPECTED_HOST}/{EXPECTED_DATABASE}"
    )

    with pytest.raises(ValueError, match="SSL"):
        validate_target(settings)


@pytest.mark.parametrize("sslmode", ["disable", "allow", "prefer"])
def test_rejects_ssl_modes_that_do_not_require_encryption(sslmode):
    with pytest.raises(ValueError, match="SSL"):
        validate_target(valid_settings(sslmode=sslmode))


def test_rejects_non_production_environment():
    settings = valid_settings()
    settings.environment = "development"

    with pytest.raises(ValueError, match="production"):
        validate_target(settings)


def test_rejects_unexpected_licensing_provider():
    settings = valid_settings()
    settings.licensing_provider = "lemonsqueezy"

    with pytest.raises(ValueError, match="provider"):
        validate_target(settings)


def test_rejects_unexpected_database_host():
    settings = valid_settings()
    settings.database_url = (
        "postgresql://user:password@wrong-host.example/neondb?sslmode=require"
    )

    with pytest.raises(ValueError, match="hostname"):
        validate_target(settings)


def test_rejects_unexpected_database_name():
    settings = valid_settings()
    settings.database_url = (
        f"postgresql://user:password@{EXPECTED_HOST}/wrong_database"
        "?sslmode=require"
    )

    with pytest.raises(ValueError, match="(?i)database name"):
        validate_target(settings)
