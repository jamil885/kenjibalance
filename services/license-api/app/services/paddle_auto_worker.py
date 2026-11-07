"""Sandbox-only one-shot Paddle fulfillment worker.

Default: read-only preview. --execute prepares verified purchases;
--send-emails requires --execute and explicitly enables Nitrosend delivery.
No scheduler or webhook calls this module yet.
"""
import argparse
from getpass import getpass

from sqlalchemy import func, select

from app.config import get_settings
from app.db.session import SessionLocal
from app.models.webhook_event import WebhookEvent
from app.services.nitrosend_license import NitrosendLicenseClient
from app.services.paddle_dispatch import dispatch_prepared_deliveries, prepared_transaction_ids
from app.services.paddle_event_cli import check_sandbox_settings
from app.services.paddle_environment import check_worker_settings
from app.services.paddle_event_delivery import process_queued_purchase_deliveries
from app.services.paddle_verification import PaddleVerificationClient


def run_once(db, settings, verifier=None, sender=None, *, execute=False, send_emails=False):
    """Return counts without exposing buyer data or license keys.

    Requires explicit execute for DB writes and explicit send_emails for mail.
    Both modes are limited to a separate Sandbox development database.
    """
    check_worker_settings(settings)
    if send_emails and not execute:
        raise ValueError("--send-emails requires --execute")
    if send_emails and settings.email_delivery != "nitrosend":
        raise ValueError("Nitrosend is required before sending license email")

    queued = db.scalar(select(func.count()).select_from(WebhookEvent).where(
        WebhookEvent.provider == "paddle",
        WebhookEvent.event_type == "transaction.completed",
        WebhookEvent.transaction_id.is_not(None),
        WebhookEvent.status == "RECEIVED",
        WebhookEvent.dedupe_key.like("evt_%"),
    ))
    ready = len(prepared_transaction_ids(db, settings))
    if not execute:
        return {"queued": queued, "ready": ready, "processed": 0, "sent": 0}

    if verifier is None:
        raise ValueError("Paddle verification client required")
    processed = process_queued_purchase_deliveries(db, settings, verifier)
    ready = len(prepared_transaction_ids(db, settings))
    sent = 0
    if send_emails:
        if sender is None:
            raise ValueError("Nitrosend client required")
        sent = dispatch_prepared_deliveries(db, settings, verifier, sender)
    return {"queued": queued, "ready": ready, "processed": processed, "sent": sent}


def main() -> None:
    parser = argparse.ArgumentParser(description="Paddle Sandbox one-shot worker (defaults to read-only)")
    parser.add_argument("--execute", action="store_true", help="Verify new payments and prepare deliveries")
    parser.add_argument("--send-emails", action="store_true", help="With --execute, send verified prepared licenses by Nitrosend")
    args = parser.parse_args()
    settings = get_settings()
    check_sandbox_settings(settings)
    if args.send_emails and not args.execute:
        parser.error("--send-emails requires --execute")
    if args.send_emails and settings.email_delivery != "nitrosend":
        parser.error("EMAIL_DELIVERY must be nitrosend")

    verifier = None
    sender = None
    if args.execute:
        api_key = settings.paddle_api_key or getpass("Paddle Sandbox API key (hidden): ").strip()
        if not api_key.startswith("pdl_sdbx_apikey_"):
            parser.error("Paddle Sandbox API key required")
        cfg = settings.model_copy(update={"paddle_api_key": api_key})
        verifier = PaddleVerificationClient(cfg)
        if args.send_emails:
            if not settings.nitrosend_api_key:
                parser.error("NITROSEND_API_KEY is required for actual mail")
            sender = NitrosendLicenseClient(settings.nitrosend_api_key)
    else:
        cfg = settings

    with SessionLocal() as db:
        result = run_once(
            db, cfg, verifier, sender,
            execute=args.execute,
            send_emails=args.send_emails,
        )
    print(f"Queued real Paddle events: {result['queued']}")
    print(f"Eligible prepared deliveries: {result['ready']}")
    print(f"Events processed now: {result['processed']}")
    print(f"License emails sent now: {result['sent']}")
    if not args.execute:
        print("PREVIEW ONLY: no database changes and no emails sent.")
    elif not args.send_emails:
        print("NO EMAILS: delivery requires separate --send-emails authorization.")


if __name__ == "__main__":
    main()
