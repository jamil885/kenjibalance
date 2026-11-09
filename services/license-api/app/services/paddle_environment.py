"""Fail-closed environment gate for Paddle purchase preparation.

Only the established Sandbox path is enabled by default. Paddle Live needs
a dedicated opt-in and an isolated production Neon database. This function
does not enable HTTP workers, license delivery or public checkout.
"""
from sqlalchemy.engine import make_url

from app.config import Settings


def check_live_database_identity(settings: Settings) -> None:
    """Pin Live to the expected database and exact Neon hostname."""
    url = make_url(settings.database_url)
    host = (url.host or "").lower()
    name = settings.paddle_live_database_name
    expected_host = (settings.paddle_live_database_host or "").strip().lower()

    if not url.drivername.startswith("postgresql"):
        raise ValueError("Live database driver is not PostgreSQL")
    if not host.endswith(".neon.tech"):
        raise ValueError("Live database hostname is not a Neon endpoint")
    if url.database != name:
        raise ValueError("Live database name does not match configured identity")
    if not expected_host:
        raise ValueError("Live database requires an explicitly pinned Neon hostname")
    if not expected_host.endswith(".neon.tech") or "-pooler" in expected_host:
        raise ValueError("Live database hostname must be a direct Neon endpoint")
    if "-pooler." in host:
        host = host.replace("-pooler.", ".", 1)
    elif "-pooler" in host:
        raise ValueError("Live database hostname has an invalid pooler suffix")
    if host != expected_host:
        raise ValueError("Live database hostname does not match configured identity")


def require_paddle_purchase_environment(settings: Settings) -> None:
    if settings.environment == "development" and settings.paddle_sandbox:
        return

    if not (
        settings.environment == "production"
        and settings.licensing_provider == "paddle"
        and not settings.paddle_sandbox
        and settings.paddle_live_processing_enabled
    ):
        raise ValueError("Paddle purchase processing is not enabled for this environment")

    check_live_database_identity(settings)

    if not settings.paddle_api_key or not settings.paddle_api_key.startswith("pdl_live_apikey_"):
        raise ValueError("Paddle Live API credentials required")
    if not settings.paddle_webhook_secret:
        raise ValueError("Paddle Live webhook secret required")

    required_catalog = {
        "main product": settings.paddle_main_product_id,
        "main price": settings.paddle_main_price_id,
        "extra product": settings.paddle_extra_device_product_id,
        "extra price": settings.paddle_extra_device_price_id,
    }
    if not all(required_catalog.values()):
        raise ValueError("Paddle Live catalog IDs required")
    if not settings.license_encryption_key or not settings.license_key_pepper:
        raise ValueError("Paddle Live license encryption settings required")


def check_worker_settings(settings: Settings) -> None:
    """Allow Sandbox worker, or explicitly enabled isolated Paddle Live worker.

    HTTP execute/delivery opt-ins remain separate and are checked by routes.
    """
    if settings.environment == "development" and settings.paddle_sandbox:
        from app.services.paddle_event_cli import check_sandbox_settings
        check_sandbox_settings(settings)
        return
    require_paddle_purchase_environment(settings)


def check_adjustment_preview_settings(settings: Settings) -> None:
    """Allow authenticated read-only queue counts with processing disabled."""
    if settings.environment == "development" and settings.paddle_sandbox:
        from app.services.paddle_event_cli import check_sandbox_settings
        check_sandbox_settings(settings)
        return
    if settings.environment != "production":
        raise ValueError("preview environment is not production")
    if settings.licensing_provider != "paddle":
        raise ValueError("preview licensing provider is not paddle")
    if settings.paddle_sandbox:
        raise ValueError("preview sandbox flag is enabled")
    check_live_database_identity(settings)
