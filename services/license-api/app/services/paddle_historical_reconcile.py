"""Reconcile one already-fulfilled historical Paddle Sandbox base purchase.

No new license or email can be created by this command. The extra-device
transaction is intentionally not touched. Read-only unless --execute.
"""
import argparse
from getpass import getpass

import httpx
from sqlalchemy import select

from app.config import get_settings
from app.db.session import SessionLocal
from app.models.license import License
from app.models.license_delivery import LicenseDelivery
from app.models.webhook_event import WebhookEvent
from app.security.hashing import email_hash
from app.services.licenses import utcnow
from app.services.paddle_event_audit import check_settings, find_event_transactions
from app.services.paddle_verification import PaddleVerificationClient

MAIN_EVENT_ID = "evt_01m5gdkj30rcjj75twm429j44d"
MAIN_TRANSACTION_ID = "txn_01m5gdghefrrmz845qygs0t8av"


def reconcile_existing_main_purchase(db, settings, verifier, matching_events, *, execute=False):
    """Require a paid and already SENT license before marking its event processed."""
    check_settings(settings)
    if matching_events.get(MAIN_EVENT_ID) != MAIN_TRANSACTION_ID:
        raise ValueError("Paddle event/transaction mapping could not be verified")
    verified_id, buyer = verifier.verify_main_purchase(MAIN_TRANSACTION_ID)
    if verified_id != MAIN_TRANSACTION_ID:
        raise ValueError("Paddle transaction mismatch")
    verifier.verify_no_refund(MAIN_TRANSACTION_ID)
    event = db.scalar(select(WebhookEvent).where(
        WebhookEvent.provider == "paddle",
        WebhookEvent.dedupe_key == MAIN_EVENT_ID,
        WebhookEvent.event_type == "transaction.completed",
    ).with_for_update())
    if event is None or event.status not in {"RECEIVED", "PROCESSED"}:
        raise ValueError("historical main purchase event is missing or unexpected")
    if event.transaction_id not in {None, MAIN_TRANSACTION_ID}:
        raise ValueError("historical event already linked to another transaction")
    license_row = db.scalar(select(License).where(
        License.provider == "paddle",
        License.provider_order_id == MAIN_TRANSACTION_ID,
        License.status == "ACTIVE",
    ))
    if license_row is None:
        raise ValueError("existing active Paddle license not found")
    if license_row.email_hash != email_hash(settings.email_hash_pepper, buyer):
        raise ValueError("existing license buyer does not match Paddle")
    delivery = db.scalar(select(LicenseDelivery).where(
        LicenseDelivery.license_id == license_row.id,
        LicenseDelivery.status == "SENT",
    ))
    if delivery is None or not delivery.provider_message_id or delivery.sent_at is None:
        raise ValueError("existing confirmed SENT delivery not found")
    if delivery.recipient_hash != email_hash(settings.email_hash_pepper, buyer):
        raise ValueError("recorded delivery recipient differs from Paddle buyer")
    if not execute:
        return "VERIFIED_READ_ONLY"
    event.transaction_id = MAIN_TRANSACTION_ID
    event.status = "PROCESSED"
    if event.processed_at is None:
        event.processed_at = utcnow()
    db.commit()
    return "RECONCILED"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--execute", action="store_true", help="Mark verified already-delivered base event processed")
    args = parser.parse_args()
    settings = get_settings()
    check_settings(settings)
    print("Target: one historical Paddle base purchase, already delivered.")
    print("Extra-device event will not be modified. No emails or licenses will be generated.")
    token = getpass("Paddle Sandbox API key (hidden): ").strip()
    if not token.startswith("pdl_sdbx_apikey_"):
        raise ValueError("Paddle Sandbox API key required")
    cfg = settings.model_copy(update={"paddle_api_key": token})
    with httpx.Client(timeout=20.0) as client:
        matches = find_event_transactions(client, token, {MAIN_EVENT_ID})
    with SessionLocal() as db:
        status = reconcile_existing_main_purchase(
            db, cfg, PaddleVerificationClient(cfg),
            matches, execute=args.execute,
        )
    print("Historical main event status:", status)
    print("New license generated: NO")
    print("License email sent: NO")


if __name__ == "__main__":
    main()
