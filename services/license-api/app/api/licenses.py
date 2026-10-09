from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.license import (
    ActivateLicenseRequest,
    DeactivateLicenseRequest,
    DeactivateLicenseResponse,
    ExtraDeviceCheckoutRequest,
    ExtraDeviceCheckoutResponse,
    LicenseAccessResponse,
    PurchaseCheckoutRequest,
    PurchaseCheckoutResponse,
    ValidateLicenseRequest,
)
from app.security.signing import TokenSigner
from app.services.licenses import LicenseConfigurationError, LicenseError, LicenseService


router = APIRouter(prefix="/v1/licenses", tags=["licenses"])


def _raise_license_error(exc: LicenseError) -> None:
    detail = {"code": exc.code, "message": str(exc), **exc.data}
    raise HTTPException(status_code=exc.http_status, detail=detail) from exc


def _service(db: Session, settings: Settings) -> LicenseService:
    try:
        return LicenseService(
            db=db,
            settings=settings,
            signer=TokenSigner(settings.signing_private_key_b64),
        )
    except LicenseConfigurationError as exc:
        _raise_license_error(exc)
        raise AssertionError("unreachable")


@router.post("/activate", response_model=LicenseAccessResponse)
def activate_license(
    payload: ActivateLicenseRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LicenseAccessResponse:
    try:
        result = _service(db, settings).activate(
            email=str(payload.email),
            license_key=payload.license_key,
            device_digest_value=payload.device_digest,
            installation_id=payload.installation_id,
            device_name=payload.device_name,
            platform=payload.platform,
        )
    except LicenseError as exc:
        _raise_license_error(exc)
    return LicenseAccessResponse.model_validate(result)


@router.post("/validate", response_model=LicenseAccessResponse)
def validate_license(
    payload: ValidateLicenseRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LicenseAccessResponse:
    try:
        result = _service(db, settings).validate(
            device_token=payload.device_token,
            device_digest_value=payload.device_digest,
        )
    except LicenseError as exc:
        _raise_license_error(exc)
    return LicenseAccessResponse.model_validate(result)


@router.post("/deactivate", response_model=DeactivateLicenseResponse)
def deactivate_license(
    payload: DeactivateLicenseRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DeactivateLicenseResponse:
    try:
        _service(db, settings).deactivate(
            device_token=payload.device_token,
            device_digest_value=payload.device_digest,
        )
    except LicenseError as exc:
        _raise_license_error(exc)
    return DeactivateLicenseResponse()



@router.post("/purchase-checkout", response_model=PurchaseCheckoutResponse)
def purchase_checkout(
    payload: PurchaseCheckoutRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PurchaseCheckoutResponse:
    try:
        url = _service(db, settings).client.create_base_checkout(
            email=str(payload.email) if payload.email else None
        )
    except LicenseError as exc:
        _raise_license_error(exc)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return PurchaseCheckoutResponse(checkout_url=url)


@router.post("/extra-device-checkout", response_model=ExtraDeviceCheckoutResponse)
def extra_device_checkout(
    payload: ExtraDeviceCheckoutRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ExtraDeviceCheckoutResponse:
    try:
        url = _service(db, settings).extra_device_checkout(
            email=str(payload.email),
            license_key=payload.license_key,
        )
    except LicenseError as exc:
        _raise_license_error(exc)
    return ExtraDeviceCheckoutResponse(checkout_url=url)
