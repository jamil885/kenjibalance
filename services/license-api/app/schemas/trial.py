import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.security.hashing import validate_device_digest


class RequestCodeRequest(BaseModel):
    email: EmailStr
    device_digest: str

    @field_validator("device_digest")
    @classmethod
    def validate_digest(cls, value: str) -> str:
        return validate_device_digest(value)


class RequestCodeResponse(BaseModel):
    status: str = "CODE_SENT"
    verification_id: uuid.UUID
    expires_in_seconds: int


class StartTrialRequest(BaseModel):
    verification_id: uuid.UUID
    email: EmailStr
    device_digest: str
    code: str = Field(pattern=r"^\d{6}$")

    @field_validator("device_digest")
    @classmethod
    def validate_digest(cls, value: str) -> str:
        return validate_device_digest(value)


class RefreshTrialRequest(BaseModel):
    lease: str = Field(min_length=32)
    device_digest: str

    @field_validator("device_digest")
    @classmethod
    def validate_digest(cls, value: str) -> str:
        return validate_device_digest(value)


class TrialLeaseResponse(BaseModel):
    status: str
    trial_id: uuid.UUID
    trial_expires_at: datetime
    lease_expires_at: datetime
    lease: str
