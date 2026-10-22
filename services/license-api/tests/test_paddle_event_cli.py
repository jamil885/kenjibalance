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
