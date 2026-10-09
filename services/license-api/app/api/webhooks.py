import hashlib
import hmac
import json
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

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
