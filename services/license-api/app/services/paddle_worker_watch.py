"""Bounded periodic runner for the Paddle Sandbox fulfillment worker.

Defaults to read-only observation. Has no background daemon or service.
Explicit --execute enables verified fulfillment, while --send-emails additionally
requires --execute. Stops immediately on an error to avoid unsafe retries.
"""
import argparse
from getpass import getpass
from time import sleep

from app.config import get_settings
from app.db.session import SessionLocal
from app.services.nitrosend_license import NitrosendLicenseClient
from app.services.paddle_auto_worker import run_once
from app.services.paddle_event_cli import check_sandbox_settings
from app.services.paddle_verification import PaddleVerificationClient


def watch(settings, *, cycles: int = 3, interval: int = 5, execute=False,
          send_emails=False, verifier=None, sender=None, sleep_fn=sleep,
          session_factory=SessionLocal) -> list[dict]:
    check_sandbox_settings(settings)
    if not 1 <= cycles <= 100:
        raise ValueError("cycles must be between 1 and 100")
    if not 1 <= interval <= 3600:
        raise ValueError("interval must be between 1 and 3600 seconds")
    if send_emails and not execute:
        raise ValueError("sending email requires --execute")
    results = []
    for i in range(cycles):
        # Fresh session on each pass; failures stop the loop immediately.
        with session_factory() as db:
            result = run_once(
                db, settings, verifier, sender,
                execute=execute, send_emails=send_emails,
            )
        results.append(result)
        print(
            f"Cycle {i + 1}/{cycles}: queued={result['queued']} "
            f"ready={result['ready']} processed={result['processed']} "
            f"emails_sent={result['sent']}",
            flush=True,
        )
        if i + 1 < cycles:
            sleep_fn(interval)
    return results


def main():
    parser = argparse.ArgumentParser(description="Bounded Paddle Sandbox worker (read-only by default)")
    parser.add_argument("--cycles", type=int, default=3)
    parser.add_argument("--interval", type=int, default=5, help="Seconds between checks")
    parser.add_argument("--execute", action="store_true", help="Prepare verified purchases")
    parser.add_argument("--send-emails", action="store_true", help="Requires --execute; send prepared licenses")
    args = parser.parse_args()
    settings = get_settings()
    check_sandbox_settings(settings)
    if args.send_emails and not args.execute:
        parser.error("--send-emails requires --execute")
    if args.send_emails and settings.email_delivery != "nitrosend":
        parser.error("Nitrosend must be configured before sending")
    verifier = None
    sender = None
    cfg = settings
    if args.execute:
        api_key = settings.paddle_api_key or getpass("Paddle Sandbox API key (hidden): ").strip()
        if not api_key.startswith("pdl_sdbx_apikey_"):
            parser.error("Paddle Sandbox API key required")
        cfg = settings.model_copy(update={"paddle_api_key": api_key})
        verifier = PaddleVerificationClient(cfg)
        if args.send_emails:
            if not settings.nitrosend_api_key:
                parser.error("NITROSEND_API_KEY required")
            sender = NitrosendLicenseClient(settings.nitrosend_api_key)
    watch(cfg, cycles=args.cycles, interval=args.interval,
          execute=args.execute, send_emails=args.send_emails,
          verifier=verifier, sender=sender)
    print("Finished. No permanent scheduler installed.")


if __name__ == "__main__":
    main()
