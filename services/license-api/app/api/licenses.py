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
    DeactivateManagedDeviceRequest,
    LicenseAccessResponse,
    LicenseManagementCodeRequest,
    LicenseManagementCodeResponse,
    LicenseManagementSessionRequest,
    LicenseManagementSessionResponse,
    LicenseManagementVerifyRequest,
    ManagedDevice,
    ManagedDevicesResponse,
    PurchaseCheckoutRequest,
    PurchaseCheckoutResponse,
    ValidateLicenseRequest,
)
from app.security.signing import TokenSigner
from app.services.email import build_email_sender
from app.services.license_management import LicenseManagementService
from app.services.licenses import LicenseConfigurationError, LicenseError, LicenseService
from app.services.paddle_checkout import PaddleCheckoutClient, PaddleCheckoutError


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
        raise AssertionError("unreachable") from exc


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



@router.post("/paddle-checkout", response_model=PurchaseCheckoutResponse)
def paddle_purchase_checkout(
    payload: PurchaseCheckoutRequest,
    settings: Annotated[Settings, Depends(get_settings)],
) -> PurchaseCheckoutResponse:
    """Create a Paddle-only checkout URL; never fall back to another provider."""
    if settings.licensing_provider != "paddle":
        raise HTTPException(status_code=503, detail="Paddle checkout is not configured")
    try:
        return PurchaseCheckoutResponse(checkout_url=PaddleCheckoutClient(settings).base_checkout())
    except PaddleCheckoutError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.post("/purchase-checkout", response_model=PurchaseCheckoutResponse)
def purchase_checkout(
    payload: PurchaseCheckoutRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> PurchaseCheckoutResponse:
    if settings.licensing_provider == "paddle":
        try:
            return PurchaseCheckoutResponse(checkout_url=PaddleCheckoutClient(settings).base_checkout())
        except PaddleCheckoutError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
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
    if settings.licensing_provider == "paddle":
        try:
            url = PaddleCheckoutClient(settings).extra_device_checkout(
                db, email=str(payload.email), license_key=payload.license_key,
            )
            return ExtraDeviceCheckoutResponse(checkout_url=url)
        except PaddleCheckoutError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
    try:
        url = _service(db, settings).extra_device_checkout(
            email=str(payload.email),
            license_key=payload.license_key,
        )
    except LicenseError as exc:
        _raise_license_error(exc)
    return ExtraDeviceCheckoutResponse(checkout_url=url)


def _management_service(db: Session, settings: Settings) -> LicenseManagementService:
    return LicenseManagementService(
        db=db,
        settings=settings,
        signer=TokenSigner(settings.signing_private_key_b64),
        email_sender=build_email_sender(settings),
    )


@router.post("/manage/request-code", response_model=LicenseManagementCodeResponse)
def request_management_code(
    payload: LicenseManagementCodeRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LicenseManagementCodeResponse:
    try:
        verification_id, expires = _management_service(db, settings).request_code(
            email=str(payload.email),
            license_key=payload.license_key,
            device_digest_value=payload.device_digest,
        )
    except LicenseError as exc:
        _raise_license_error(exc)
    return LicenseManagementCodeResponse(
        verification_id=verification_id,
        expires_in_seconds=expires,
    )


@router.post("/manage/verify-code", response_model=LicenseManagementSessionResponse)
def verify_management_code(
    payload: LicenseManagementVerifyRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> LicenseManagementSessionResponse:
    try:
        session, expires_at = _management_service(db, settings).verify_code(
            verification_id=payload.verification_id,
            email=str(payload.email),
            device_digest_value=payload.device_digest,
            code=payload.code,
        )
    except LicenseError as exc:
        _raise_license_error(exc)
    return LicenseManagementSessionResponse(
        session=session,
        expires_at=expires_at.isoformat(),
    )


@router.post("/manage/devices", response_model=ManagedDevicesResponse)
def managed_devices(
    payload: LicenseManagementSessionRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ManagedDevicesResponse:
    try:
        devices = _management_service(db, settings).list_devices(
            session=payload.session,
            device_digest_value=payload.device_digest,
        )
    except LicenseError as exc:
        _raise_license_error(exc)
    return ManagedDevicesResponse(
        devices=[
            ManagedDevice(id=device.id, name=device.device_name, platform=device.platform)
            for device in devices
        ]
    )


@router.post("/manage/deactivate-device", response_model=ManagedDevicesResponse)
def deactivate_managed_device(
    payload: DeactivateManagedDeviceRequest,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ManagedDevicesResponse:
    try:
        devices = _management_service(db, settings).deactivate_device(
            session=payload.session,
            device_digest_value=payload.device_digest,
            device_id=payload.device_id,
        )
    except LicenseError as exc:
        _raise_license_error(exc)
    return ManagedDevicesResponse(
        devices=[
            ManagedDevice(id=device.id, name=device.device_name, platform=device.platform)
            for device in devices
        ]
    )
