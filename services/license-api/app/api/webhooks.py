import hashlib
import hmac
import json
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.models.webhook_event import WebhookEvent
from app.security.paddle import verify_paddle_signature
from app.services.licenses import utcnow

from app.config import Settings, get_settings
from app.db.session import get_db
from app.security.signing import TokenSigner
from app.services.licenses import LicenseConfigurationError, LicenseError, LicenseService


router = APIRouter(prefix="/v1/webhooks", tags=["webhooks"])


@router.post("/lemonsqueezy")
async def lemonsqueezy_webhook(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    x_signature: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    if not settings.lemonsqueezy_webhook_secret:
        raise HTTPException(status_code=503, detail="webhook secret is not configured")

    raw = await request.body()
    expected = hmac.new(
        settings.lemonsqueezy_webhook_secret.encode("utf-8"),
        raw,
        hashlib.sha256,
    ).hexdigest()
    if not x_signature or not hmac.compare_digest(expected, x_signature):
        raise HTTPException(status_code=401, detail="invalid webhook signature")

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="invalid webhook JSON") from exc

    event_name = (payload.get("meta") or {}).get("event_name")
    if event_name not in {"order_created", "order_refunded"}:
        return {"status": "ignored"}

    attributes = (payload.get("data") or {}).get("attributes") or {}
    if attributes.get("test_mode") is not settings.lemonsqueezy_test_mode:
        raise HTTPException(status_code=400, detail="webhook mode does not match server mode")

    try:
        service = LicenseService(
            db=db,
            settings=settings,
            signer=TokenSigner(settings.signing_private_key_b64),
        )
        if event_name == "order_created":
            service.process_extra_device_order(payload)
        else:
            service.process_order_refund(payload)
    except LicenseConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except LicenseError as exc:
        raise HTTPException(
            status_code=exc.http_status,
            detail={"code": exc.code, "message": str(exc), **exc.data},
        ) from exc
    return {"status": "ok"}


@router.post("/paddle")
async def paddle_webhook(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    paddle_signature: Annotated[str | None, Header(alias="Paddle-Signature")] = None,
) -> dict[str, str]:
    """Persist signed events; defer purchase verification and fulfillment."""
    if not settings.paddle_webhook_secret:
        raise HTTPException(status_code=503, detail="Paddle webhook secret is not configured")
    raw = await request.body()
    if not verify_paddle_signature(raw, paddle_signature, settings.paddle_webhook_secret):
        raise HTTPException(status_code=401, detail="invalid Paddle webhook signature")
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400, detail="invalid Paddle webhook JSON") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="invalid Paddle webhook payload")
    event_id = payload.get("event_id")
    event_type = payload.get("event_type")
    if not isinstance(event_id, str) or not (
        event_id.startswith("evt_")
        or event_id.startswith("ntfsimevt_")
    ):
        raise HTTPException(status_code=400, detail="missing Paddle event ID")
    if not isinstance(event_type, str) or len(event_type) > 64:
        raise HTTPException(status_code=400, detail="invalid Paddle event type")
    if db.scalar(select(WebhookEvent.id).where(
        WebhookEvent.provider == "paddle",
        WebhookEvent.dedupe_key == event_id,
    )):
        return {"status": "duplicate"}
    is_simulation = event_id.startswith("ntfsimevt_")
    transaction_id = None
    if event_type in {"transaction.completed", "adjustment.created", "adjustment.updated"} and not is_simulation:
        data = payload.get("data")
        if not isinstance(data, dict):
            raise HTTPException(status_code=400, detail="missing Paddle event data")
        # An adjustment's data.id is adj_*, not txn_*; retain its actual
        # transaction_id for a separate verified refund/dispute worker.
        candidate = (
            data.get("id")
            if event_type == "transaction.completed"
            else data.get("transaction_id")
        )
        if not isinstance(candidate, str) or not candidate.startswith("txn_") or len(candidate) > 128:
            raise HTTPException(status_code=400, detail="invalid Paddle transaction ID")
        transaction_id = candidate
    db.add(WebhookEvent(
        provider="paddle",
        dedupe_key=event_id,
        event_type=event_type,
        transaction_id=transaction_id,
        status="IGNORED" if is_simulation else "RECEIVED",
        received_at=utcnow(),
        processed_at=None,
    ))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return {"status": "duplicate"}
    # Signed simulation events are inert in both Sandbox and Live: no transaction
    # is attached, and they are never queued for purchase or refund processing.
    # This endpoint never issues a license or calls the Paddle API.
    return {"status": "recorded"}
