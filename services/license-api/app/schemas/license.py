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
