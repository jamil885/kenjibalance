"""Authenticated, read-only Paddle Sandbox worker inspection endpoint.

Never processes purchases or sends email. Scheduled fulfillment needs a
separate reviewed implementation and explicit activation.
"""
import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.session import get_db
from app.services.paddle_auto_worker import run_once
from app.services.paddle_event_cli import check_sandbox_settings
from app.services.paddle_verification import PaddleVerificationClient
from app.services.paddle_worker_lock import exclusive_paddle_worker


router = APIRouter(prefix="/v1/internal/paddle-worker", tags=["internal"], include_in_schema=False)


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
        check_sandbox_settings(settings)
    except ValueError:
        raise HTTPException(status_code=503, detail="Sandbox worker unavailable") from None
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
        check_sandbox_settings(settings)
    except ValueError:
        raise HTTPException(status_code=503, detail="Sandbox worker unavailable") from None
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
