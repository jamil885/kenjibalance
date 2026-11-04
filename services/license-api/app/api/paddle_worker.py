"""Authenticated Sandbox worker endpoints; execution and delivery require separate opt-ins."""
import hmac
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.session import get_db
from app.services.paddle_auto_worker import run_once
from app.services.paddle_dispatch import dispatch_prepared_deliveries, prepared_transaction_ids
from app.services.nitrosend_license import NitrosendLicenseClient
from app.services.paddle_environment import check_worker_settings, check_adjustment_preview_settings
from app.services.paddle_verification import PaddleVerificationClient
from app.services.paddle_worker_lock import exclusive_paddle_worker
from app.services.paddle_refund_worker import process_queued_paddle_adjustments
from app.services.paddle_adjustment_monitor import adjustment_queue_summary
from app.services.paddle_adjustment_reconcile import reconcile_paddle_adjustment
from app.services.paddle_verification import PaddleVerificationError


router = APIRouter(prefix="/v1/internal/paddle-worker", tags=["internal"], include_in_schema=False)

logger = logging.getLogger(__name__)


@router.post("/preview")
def preview_paddle_worker(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    x_worker_token: Annotated[str | None, Header(alias="X-Worker-Token")] = None,
) -> dict[str, int | str]:
    """Permit only a trusted scheduler to read queue counts in the isolated Sandbox."""
    configured = settings.paddle_worker_http_secret
    if not configured or not x_worker_token or not hmac.compare_digest(x_worker_token, configured):
        raise HTTPException(status_code=401, detail="unauthorized")
    try:
        check_worker_settings(settings)
    except ValueError:
        raise HTTPException(status_code=503, detail="Paddle worker unavailable") from None
    result = run_once(db, settings, execute=False, send_emails=False)
    return {"status": "preview", **result}


@router.post("/execute")
def execute_paddle_worker(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    x_worker_token: Annotated[str | None, Header(alias="X-Worker-Token")] = None,
) -> dict[str, int | str]:
    """Explicit opt-in; prepare verified Sandbox purchases, never send email."""
    configured = settings.paddle_worker_http_secret
    if not configured or not x_worker_token or not hmac.compare_digest(x_worker_token, configured):
        raise HTTPException(status_code=401, detail="unauthorized")
    if not settings.paddle_worker_http_execute_enabled:
        raise HTTPException(status_code=503, detail="Paddle processing endpoint disabled")
    try:
        check_worker_settings(settings)
    except ValueError:
        raise HTTPException(status_code=503, detail="Paddle worker unavailable") from None
    # This lock is on a separate, retained PostgreSQL connection; internal
    # fulfillment commits therefore cannot release it prematurely.
    with exclusive_paddle_worker() as acquired:
        if not acquired:
            return {"status": "busy", "queued": 0, "ready": 0, "processed": 0, "sent": 0}
        verifier = PaddleVerificationClient(settings)
        result = run_once(
            db, settings, verifier, execute=True, send_emails=False,
        )
    return {"status": "processed", **result}


@router.post("/deliver")
def deliver_paddle_licenses(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    x_worker_token: Annotated[str | None, Header(alias="X-Worker-Token")] = None,
) -> dict[str, int | str]:
    """Only send already-prepared, signed-event-verified Sandbox purchases.

    A separate disabled-by-default flag gates actual Nitrosend mail.
    Never prepares new purchases here: /execute must run first.
    """
    configured = settings.paddle_worker_http_secret
    if not configured or not x_worker_token or not hmac.compare_digest(x_worker_token, configured):
        raise HTTPException(status_code=401, detail="unauthorized")
    if not settings.paddle_worker_http_delivery_enabled:
        raise HTTPException(status_code=503, detail="Paddle email delivery disabled")
    try:
        check_worker_settings(settings)
    except ValueError:
        raise HTTPException(status_code=503, detail="Paddle worker unavailable") from None
    if settings.email_delivery != "nitrosend" or not settings.nitrosend_api_key or not settings.nitrosend_from:
        raise HTTPException(status_code=503, detail="Nitrosend unavailable")
    with exclusive_paddle_worker() as acquired:
        if not acquired:
            return {"status": "busy", "ready": 0, "sent": 0}
        ready = len(prepared_transaction_ids(db, settings))
        if ready == 0:
            return {"status": "delivered", "ready": 0, "sent": 0}
        verifier = PaddleVerificationClient(settings)
        sender = NitrosendLicenseClient(settings.nitrosend_api_key)
        sent = dispatch_prepared_deliveries(db, settings, verifier, sender)
    return {"status": "delivered", "ready": ready, "sent": sent}


@router.post("/adjustments")
def process_paddle_adjustment_worker(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    x_worker_token: Annotated[str | None, Header(alias="X-Worker-Token")] = None,
) -> dict[str, int | str]:
    """Explicitly enabled Paddle refund verification; no purchase/email actions."""
    configured = settings.paddle_worker_http_secret
    if not configured or not x_worker_token or not hmac.compare_digest(x_worker_token, configured):
        raise HTTPException(status_code=401, detail="unauthorized")
    if not settings.paddle_worker_http_adjustments_enabled:
        raise HTTPException(status_code=503, detail="Paddle adjustment processing disabled")
    try:
        check_worker_settings(settings)
    except ValueError:
        raise HTTPException(status_code=503, detail="Paddle worker unavailable") from None
    with exclusive_paddle_worker() as acquired:
        if not acquired:
            return {"status": "busy", "processed": 0}
        verifier = PaddleVerificationClient(settings)
        processed = process_queued_paddle_adjustments(db, settings, verifier)
    return {"status": "processed", "processed": processed}


@router.post("/adjustments/preview")
def preview_paddle_adjustments(
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    x_worker_token: Annotated[str | None, Header(alias="X-Worker-Token")] = None,
) -> dict[str, int | str]:
    """Read-only adjustment backlog summary; safe while processing is disabled."""
    configured = settings.paddle_worker_http_secret
    if not configured or not x_worker_token or not hmac.compare_digest(x_worker_token, configured):
        raise HTTPException(status_code=401, detail="unauthorized")
    try:
        check_adjustment_preview_settings(settings)
    except ValueError as exc:
        logger.warning("Paddle adjustment preview blocked: %s", exc)
        raise HTTPException(status_code=503, detail="Paddle worker unavailable") from None
    return {"status": "preview", **adjustment_queue_summary(db)}


@router.post("/adjustments/reconcile/{event_id}")
def reconcile_reviewed_paddle_adjustment(
    event_id: str,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    x_worker_token: Annotated[str | None, Header(alias="X-Worker-Token")] = None,
) -> dict[str, str]:
    """Operator-triggered review of exactly one signed Paddle adjustment."""
    configured = settings.paddle_worker_http_secret
    if not configured or not x_worker_token or not hmac.compare_digest(x_worker_token, configured):
        raise HTTPException(status_code=401, detail="unauthorized")
    if not settings.paddle_worker_http_reconcile_enabled:
        raise HTTPException(status_code=503, detail="Paddle reconciliation disabled")
    try:
        check_worker_settings(settings)
    except ValueError:
        raise HTTPException(status_code=503, detail="Paddle worker unavailable") from None
    # Reject malformed IDs before constructing a Paddle HTTP client.
    if not event_id.startswith("evt_") or len(event_id) > 128:
        raise HTTPException(status_code=400, detail="invalid event ID")
    with exclusive_paddle_worker() as acquired:
        if not acquired:
            return {"status": "busy"}
        verifier = PaddleVerificationClient(settings)
        try:
            outcome = reconcile_paddle_adjustment(db, settings, verifier, event_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except PaddleVerificationError as exc:
            raise HTTPException(status_code=503, detail="Paddle verification unavailable") from exc
    return {"status": outcome.lower()}
