"""Operator-only entry point for Paddle Sandbox event processing.

Preview is read-only. Processing requires --execute, the isolated local test
database and configured Sandbox credentials. Nothing sends email.
Run: python -m app.services.paddle_event_cli [--execute]
"""
import argparse

from sqlalchemy import func, select
from sqlalchemy.engine import make_url

from app.config import get_settings
from app.db.session import SessionLocal
from app.models.webhook_event import WebhookEvent
from app.services.paddle_event_delivery import process_queued_purchase_deliveries
from app.services.paddle_verification import PaddleVerificationClient


def check_sandbox_settings(settings) -> None:
    if settings.environment != "development" or not settings.paddle_sandbox:
        raise ValueError("This operator command is restricted to Paddle Sandbox development")
    url = make_url(settings.database_url)
    if url.database != "kenjibalance_paddle_test" or not url.drivername.startswith("postgresql"):
        raise ValueError("This operator command requires the isolated kenjibalance_paddle_test PostgreSQL database")
    host = (url.host or "").lower()
    # Local development remains supported. Cloud execution must be explicitly
    # opted into and must target the separate Neon Sandbox database.
    if host in {"localhost", "127.0.0.1", "::1"}:
        return
    if not (
        settings.paddle_cloud_worker_enabled
        and host.endswith(".neon.tech")
        and settings.paddle_api_key
        and settings.paddle_api_key.startswith("pdl_sdbx_apikey_")
    ):
        raise ValueError("Cloud Paddle worker requires explicit opt-in, Neon host and Sandbox API key")


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect or process Paddle Sandbox purchase events (no emails)")
    parser.add_argument("--execute", action="store_true", help="Verify payments and prepare licenses; otherwise read-only")
    args = parser.parse_args()
    settings = get_settings()
    check_sandbox_settings(settings)
    with SessionLocal() as db:
        pending = db.scalar(
            select(func.count()).select_from(WebhookEvent).where(
                WebhookEvent.provider == "paddle",
                WebhookEvent.event_type == "transaction.completed",
                WebhookEvent.transaction_id.is_not(None),
                WebhookEvent.status == "RECEIVED",
                WebhookEvent.dedupe_key.like("evt_%"),
            )
        )
        print(f"Real completed Paddle events awaiting preparation: {pending}")
        print("License emails sent by this command: 0")
        if not args.execute:
            print("PREVIEW ONLY; no database changes. Use --execute only after reviewing the count.")
            return
        if not settings.paddle_api_key:
            raise ValueError("PADDLE_API_KEY is required to verify purchases")
        count = process_queued_purchase_deliveries(
            db, settings, PaddleVerificationClient(settings)
        )
        print(f"Events successfully prepared: {count}")
        print("Emails sent: 0")


if __name__ == "__main__":
    main()
