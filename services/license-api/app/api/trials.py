from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.trial import (
    RefreshTrialRequest,
    RequestCodeRequest,
    RequestCodeResponse,
    StartTrialRequest,
    TrialLeaseResponse,
)
from app.security.signing import TokenSigner
from app.services.email import build_email_sender
from app.services.trials import TrialError, TrialService


router = APIRouter(prefix="/v1/trials", tags=["trials"])


def _service(db: Session, settings: Settings) -> TrialService:
    return TrialService(
        db=db,
        settings=settings,
        email_sender=build_email_sender(settings),
        signer=TokenSigner(settings.signing_private_key_b64),
    )


def _raise_trial_error(exc: TrialError) -> None:
    raise HTTPException(
        status_code=exc.http_status,
        detail={"code": exc.code, "message": str(exc)},
    ) from exc


@router.post("/request-code", response_model=RequestCodeResponse)
def request_code(
    payload: RequestCodeRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RequestCodeResponse:
    try:
        result = _service(db, settings).request_code(str(payload.email), payload.device_digest)
    except TrialError as exc:
        _raise_trial_error(exc)
    return RequestCodeResponse(
        verification_id=result.verification_id,
        expires_in_seconds=result.expires_in_seconds,
    )


@router.post("/start", response_model=TrialLeaseResponse)
def start_trial(
    payload: StartTrialRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TrialLeaseResponse:
    try:
        result = _service(db, settings).start_trial(
            payload.verification_id,
            str(payload.email),
            payload.device_digest,
            payload.code,
        )
    except TrialError as exc:
        _raise_trial_error(exc)
    return TrialLeaseResponse(
        status="TRIAL_ACTIVE",
        trial_id=result.trial.id,
        trial_expires_at=result.trial.expires_at,
        lease_expires_at=result.lease_expires_at,
        lease=result.lease,
    )


@router.post("/refresh", response_model=TrialLeaseResponse)
def refresh_trial(
    payload: RefreshTrialRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TrialLeaseResponse:
    try:
        result = _service(db, settings).refresh_trial(payload.lease, payload.device_digest)
    except TrialError as exc:
        _raise_trial_error(exc)
    return TrialLeaseResponse(
        status="TRIAL_ACTIVE",
        trial_id=result.trial.id,
        trial_expires_at=result.trial.expires_at,
        lease_expires_at=result.lease_expires_at,
        lease=result.lease,
    )
