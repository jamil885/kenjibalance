"""Bounded Sandbox-only dispatcher for already-prepared Paddle deliveries.

No automatic invocation. A later scheduler can call this function only after
the full sandbox flow passes E2E tests; sending is always explicit.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.services.paddle_environment import require_paddle_purchase_environment
from app.models.license import License
from app.models.license_delivery import LicenseDelivery
from app.models.webhook_event import WebhookEvent
from app.services.nitrosend_license import NitrosendLicenseClient
from app.services.paddle_send import (
    review_stale_paddle_deliveries,
    send_prepared_paddle_license,
)
from app.services.paddle_verification import PaddleVerificationClient


def prepared_transaction_ids(db: Session, settings: Settings, limit: int = 20) -> list[str]:
    """Read-only listing of eligible prepared transactions."""
    require_paddle_purchase_environment(settings)
    if not 1 <= limit <= 100:
        raise ValueError("invalid dispatch limit")
    return list(db.scalars(
        select(License.provider_order_id)
        .join(LicenseDelivery, LicenseDelivery.license_id == License.id)
        .where(
            License.provider == "paddle",
            License.status == "ACTIVE",
            LicenseDelivery.status == "PREPARED",
            License.provider_order_id.is_not(None),
            # Only issue deliveries for purchases whose genuine webhook
            # has successfully passed the queue preparation pipeline.
            select(WebhookEvent.id)
            .where(
                WebhookEvent.provider == "paddle",
                WebhookEvent.event_type == "transaction.completed",
                WebhookEvent.transaction_id == License.provider_order_id,
                WebhookEvent.status == "PROCESSED",
                WebhookEvent.dedupe_key.like("evt_%"),
            ).exists(),
        )
        .order_by(LicenseDelivery.created_at.asc())
        .limit(limit)
    ))


def dispatch_prepared_deliveries(
    db: Session,
    settings: Settings,
    verifier: PaddleVerificationClient,
    nitrosend: NitrosendLicenseClient,
    *,
    limit: int = 20,
) -> int:
    """Send each eligible email at most once; stop on uncertain provider result.

    Existing send coordinator moves SENDING to REVIEW_REQUIRED on failures.
    It never blindly retries a potentially accepted message.
    """
    # Validate every gate before performing any database mutation.
    require_paddle_purchase_environment(settings)
    if not 1 <= limit <= 100:
        raise ValueError("invalid dispatch limit")
    if settings.email_delivery != "nitrosend":
        raise ValueError("Nitrosend must be configured for Paddle dispatch")
    # Reconcile abandoned reservations only in this explicit send path.
    # Queue inspection and worker preview remain strictly read-only.
    review_stale_paddle_deliveries(db)
    transaction_ids = prepared_transaction_ids(db, settings, limit)
    sent = 0
    for transaction_id in transaction_ids:
        status, sent_now = send_prepared_paddle_license(
            db, settings, verifier, nitrosend, transaction_id
        )
        if status != "SENT":
            raise ValueError("unexpected Paddle license delivery status")
        sent += int(sent_now)
    return sent
