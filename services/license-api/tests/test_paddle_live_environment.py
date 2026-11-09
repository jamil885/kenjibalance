"""Unit tests for Paddle Live's fail-closed preparation gate."""
import pytest

from app.services.paddle_environment import require_paddle_purchase_environment


def live_settings(settings):
    return settings.model_copy(update={
        "environment": "production",
        "licensing_provider": "paddle",
        "paddle_sandbox": False,
        "paddle_live_processing_enabled": True,
        "database_url": "postgresql+psycopg://user:password@ep-example.aws.neon.tech/neondb",
        "paddle_live_database_host": "ep-example.aws.neon.tech",
        "paddle_api_key": "pdl_live_apikey_test_only",
        "paddle_webhook_secret": "pdl_ntfset_test_only",
        "paddle_main_product_id": "pro_01m5x9bva085jsj7camy5yqtdw",
        "paddle_main_price_id": "pri_01m5x9ebshg481jxas9tt2jyzx",
        "paddle_extra_device_product_id": "pro_01m5x9k5enkexc8dnayr5zayfk",
        "paddle_extra_device_price_id": "pri_01m5x9mc4vxgwftjqs7k7cht9b",
        "license_encryption_key": "test-only-encryption-key",
        "license_key_pepper": "test-only-license-pepper",
    })


def test_existing_sandbox_development_is_allowed(settings):
    cfg = settings.model_copy(update={"environment": "development", "paddle_sandbox": True})
    require_paddle_purchase_environment(cfg)


def test_live_remains_disabled_by_default(settings):
    cfg = live_settings(settings).model_copy(update={"paddle_live_processing_enabled": False})
    with pytest.raises(ValueError, match="not enabled"):
        require_paddle_purchase_environment(cfg)


def test_explicit_isolated_live_config_passes_guard(settings):
    require_paddle_purchase_environment(live_settings(settings))


@pytest.mark.parametrize("changes", [
    {"licensing_provider": "lemonsqueezy"},
    {"environment": "development"},
    {"paddle_sandbox": True},
    {"database_url": "postgresql+psycopg://u:p@ep-example.aws.neon.tech/kenjibalance_paddle_test"},
    {"database_url": "postgresql+psycopg://u:p@localhost/neondb"},
    {"paddle_api_key": "pdl_sdbx_apikey_test"},
    {"paddle_webhook_secret": None},
    {"paddle_extra_device_product_id": None},
    {"license_encryption_key": None},
])
def test_live_rejects_wrong_environment_or_missing_secrets(settings, changes):
    cfg = live_settings(settings).model_copy(update=changes)
    with pytest.raises(ValueError):
        require_paddle_purchase_environment(cfg)


def test_live_accepts_pooler_url_matching_pinned_direct_host(settings):
    cfg = live_settings(settings).model_copy(update={
        "database_url": (
            "postgresql+psycopg://user:password@"
            "ep-example-pooler.aws.neon.tech/neondb"
        ),
    })
    require_paddle_purchase_environment(cfg)


def test_live_rejects_pooler_url_with_different_hostname(settings):
    cfg = live_settings(settings).model_copy(update={
        "database_url": (
            "postgresql+psycopg://user:password@"
            "other-endpoint-pooler.aws.neon.tech/neondb"
        ),
    })
    with pytest.raises(ValueError, match="hostname does not match"):
        require_paddle_purchase_environment(cfg)
