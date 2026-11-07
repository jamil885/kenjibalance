import pytest

from app.services.paddle_event_cli import check_sandbox_settings


def test_operator_cli_allows_isolated_sandbox_database(settings):
    cfg = settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "database_url": "postgresql+psycopg://kenji:example@localhost:5432/kenjibalance_paddle_test",
    })
    check_sandbox_settings(cfg)


@pytest.mark.parametrize("overrides", [
    {"environment": "production"},
    {"paddle_sandbox": False},
    {"database_url": "postgresql+psycopg://kenji:example@localhost:5432/kenji_license"},
    {"database_url": "sqlite+pysqlite:///kenjibalance_paddle_test"},
])
def test_operator_cli_refuses_wrong_environment_or_database(settings, overrides):
    cfg = settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "database_url": "postgresql+psycopg://kenji:example@localhost:5432/kenjibalance_paddle_test",
        **overrides,
    })
    with pytest.raises(ValueError):
        check_sandbox_settings(cfg)


def test_cloud_worker_rejects_neon_until_explicitly_enabled(settings):
    cfg = settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "paddle_cloud_worker_enabled": False,
        "paddle_api_key": "pdl_sdbx_apikey_example",
        "database_url": "postgresql+psycopg://kenji:example@ep-example.aws.neon.tech/kenjibalance_paddle_test",
    })
    with pytest.raises(ValueError, match="explicit opt-in"):
        check_sandbox_settings(cfg)


def test_cloud_worker_allows_only_opted_in_neon_sandbox(settings):
    cfg = settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "paddle_cloud_worker_enabled": True,
        "paddle_api_key": "pdl_sdbx_apikey_example",
        "database_url": "postgresql+psycopg://kenji:example@ep-example.aws.neon.tech/kenjibalance_paddle_test",
    })
    check_sandbox_settings(cfg)


@pytest.mark.parametrize("overrides", [
    {"environment": "production"},
    {"paddle_sandbox": False},
    {"paddle_api_key": "pdl_live_apikey_example"},
    {"paddle_api_key": None},
    {"database_url": "postgresql+psycopg://kenji:example@ep-example.aws.neon.tech/kenji_license"},
    {"database_url": "postgresql+psycopg://kenji:example@evil.example.com/kenjibalance_paddle_test"},
    {"database_url": "sqlite+pysqlite:///kenjibalance_paddle_test"},
])
def test_cloud_worker_refuses_unsafe_configuration(settings, overrides):
    cfg = settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "paddle_cloud_worker_enabled": True,
        "paddle_api_key": "pdl_sdbx_apikey_example",
        "database_url": "postgresql+psycopg://kenji:example@ep-example.aws.neon.tech/kenjibalance_paddle_test",
        **overrides,
    })
    with pytest.raises(ValueError):
        check_sandbox_settings(cfg)
