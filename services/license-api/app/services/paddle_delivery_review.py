"""Operator-only resolution of ambiguous Paddle license email deliveries.

This module never sends or retries email. It can only record externally verified
evidence that Nitrosend already accepted a message. Persisting a resolution is
restricted to the isolated Paddle Sandbox database, even for direct callers.
"""
import argparse
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.session import SessionLocal
from app.models.license import License
from app.models.license_delivery import LicenseDelivery
from app.services.paddle_event_cli import check_sandbox_settings


def resolve_confirmed_nitrosend_delivery(
    db: Session,
    delivery_id: str,
    *,
    provider_message_id: str,
    evidence_reference: str,
    reviewed_by: str,
    execute: bool = False,
) -> str:
    """Mark REVIEW_REQUIRED as SENT only with evidence, and only in Sandbox."""
    if execute:
        # Enforce the environment/database boundary here, not only in the CLI.
        # Direct imports and calls must not be able to mutate production rows.
        settings = get_settings()
        check_sandbox_settings(settings)
        if settings.licensing_provider != "paddle" or settings.email_delivery != "nitrosend":
            raise ValueError("Paddle with Nitrosend must be configured")

    try:
        parsed_id = UUID(delivery_id)
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError("invalid delivery ID") from exc

    values = {
        "provider_message_id": provider_message_id.strip() if isinstance(provider_message_id, str) else "",
        "evidence_reference": evidence_reference.strip() if isinstance(evidence_reference, str) else "",
        "reviewed_by": reviewed_by.strip() if isinstance(reviewed_by, str) else "",
    }
    if not values["provider_message_id"] or len(values["provider_message_id"]) > 128:
        raise ValueError("a valid Nitrosend message ID is required")
    if not values["evidence_reference"] or len(values["evidence_reference"]) > 256:
        raise ValueError("a support ticket or provider evidence reference is required")
    if not values["reviewed_by"] or len(values["reviewed_by"]) > 128:
        raise ValueError("operator identity is required")

    delivery = db.scalar(
        select(LicenseDelivery)
        .where(LicenseDelivery.id == parsed_id)
        .with_for_update()
    )
    if delivery is None:
        raise ValueError("delivery not found")
    if delivery.status != "REVIEW_REQUIRED":
        raise ValueError("only REVIEW_REQUIRED deliveries can be resolved")
    license_row = db.get(License, delivery.license_id)
    if license_row is None or license_row.status != "ACTIVE" or license_row.provider != "paddle":
        raise ValueError("an active Paddle license is required")

    if not execute:
        return "VERIFIED_READ_ONLY"

    now = datetime.now(UTC)
    delivery.status = "SENT"
    delivery.provider_message_id = values["provider_message_id"]
    delivery.sent_at = now
    delivery.reviewed_at = now
    delivery.reviewed_by = values["reviewed_by"]
    delivery.review_reference = values["evidence_reference"]
    delivery.review_outcome = "CONFIRMED_SENT"
    db.commit()
    return "RESOLVED_CONFIRMED_SENT"


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Record provider-confirmed delivery; this command never sends email."
    )
    parser.add_argument("--delivery-id", required=True)
    parser.add_argument("--provider-message-id", required=True)
    parser.add_argument("--evidence-reference", required=True,
                        help="Nitrosend dashboard/support reference; never include secrets")
    parser.add_argument("--operator", required=True)
    parser.add_argument("--execute", action="store_true",
                        help="Persist the reviewed outcome (otherwise read-only)")
    parser.add_argument("--confirm-sent", action="store_true",
                        help="Explicitly attest Nitrosend confirms this exact message was accepted")
    args = parser.parse_args()

    if args.execute and not args.confirm_sent:
        parser.error("--execute also requires --confirm-sent")

    settings = get_settings()
    check_sandbox_settings(settings)
    if settings.licensing_provider != "paddle" or settings.email_delivery != "nitrosend":
        raise RuntimeError("Paddle with Nitrosend must be configured")

    with SessionLocal() as db:
        status = resolve_confirmed_nitrosend_delivery(
            db,
            args.delivery_id,
            provider_message_id=args.provider_message_id,
            evidence_reference=args.evidence_reference,
            reviewed_by=args.operator,
            execute=args.execute and args.confirm_sent,
        )
    print("Delivery review:", status)
    print("Email sent by this command: NO")
    print("Automatic retry performed: NO")


if __name__ == "__main__":
    main()
