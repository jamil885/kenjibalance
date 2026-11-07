import uuid
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.security.hashing import validate_device_digest


class ActivateLicenseRequest(BaseModel):
    email: EmailStr
    license_key: str = Field(min_length=8, max_length=256)
    device_digest: str
    installation_id: uuid.UUID
    device_name: str = Field(min_length=1, max_length=120)
    platform: Literal["windows", "linux"]

    @field_validator("device_digest")
    @classmethod
    def validate_digest(cls, value: str) -> str:
        return validate_device_digest(value)


class LicenseAccessResponse(BaseModel):
    status: str = "LICENSE_ACTIVE"
    license_id: uuid.UUID
    device_id: uuid.UUID
    device_token: str
    certificate: str
    device_limit: int
    active_devices: int


class ValidateLicenseRequest(BaseModel):
    device_token: str = Field(min_length=20)
    device_digest: str

    @field_validator("device_digest")
    @classmethod
    def validate_digest(cls, value: str) -> str:
        return validate_device_digest(value)


class DeactivateLicenseRequest(ValidateLicenseRequest):
    pass


class DeactivateLicenseResponse(BaseModel):
    status: str = "DEVICE_DEACTIVATED"


class ExtraDeviceCheckoutRequest(BaseModel):
    email: EmailStr
    license_key: str = Field(min_length=8, max_length=256)


class ExtraDeviceCheckoutResponse(BaseModel):
    status: str = "CHECKOUT_READY"
    checkout_url: str


class PurchaseCheckoutRequest(BaseModel):
    email: EmailStr | None = None


class PurchaseCheckoutResponse(BaseModel):
    status: str = "CHECKOUT_READY"
    checkout_url: str


class LicenseManagementCodeRequest(BaseModel):
    email: EmailStr
    license_key: str = Field(min_length=8, max_length=256)
    device_digest: str

    @field_validator("device_digest")
    @classmethod
    def validate_management_digest(cls, value: str) -> str:
        return validate_device_digest(value)


class LicenseManagementCodeResponse(BaseModel):
    status: str = "CODE_SENT"
    verification_id: uuid.UUID
    expires_in_seconds: int


class LicenseManagementVerifyRequest(BaseModel):
    verification_id: uuid.UUID
    email: EmailStr
    device_digest: str
    code: str = Field(pattern=r"^\d{6}$")

    @field_validator("device_digest")
    @classmethod
    def validate_verify_digest(cls, value: str) -> str:
        return validate_device_digest(value)


class LicenseManagementSessionResponse(BaseModel):
    status: str = "MANAGEMENT_AUTHORIZED"
    session: str
    expires_at: str


class LicenseManagementSessionRequest(BaseModel):
    session: str = Field(min_length=32)
    device_digest: str

    @field_validator("device_digest")
    @classmethod
    def validate_session_digest(cls, value: str) -> str:
        return validate_device_digest(value)


class ManagedDevice(BaseModel):
    id: uuid.UUID
    name: str
    platform: str


class ManagedDevicesResponse(BaseModel):
    status: str = "OK"
    devices: list[ManagedDevice]


class DeactivateManagedDeviceRequest(LicenseManagementSessionRequest):
    device_id: uuid.UUID
