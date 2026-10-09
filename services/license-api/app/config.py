from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://kenji:kenji@localhost:5432/kenji_license"

    email_hash_pepper: str = Field(min_length=16)
    device_hash_pepper: str = Field(min_length=16)
    otp_pepper: str = Field(min_length=16)
    signing_private_key_b64: str = Field(min_length=20)

    trial_duration_days: int = Field(default=14, ge=1, le=60)
    trial_lease_hours: int = Field(default=6, ge=1, le=24)
    otp_ttl_minutes: int = Field(default=10, ge=1, le=60)
    otp_max_attempts: int = Field(default=5, ge=1, le=20)
    otp_resend_cooldown_seconds: int = Field(default=60, ge=10, le=3600)

    email_delivery: Literal["console", "disabled", "resend"] = "console"
    resend_api_key: str | None = None
    email_from: str | None = None

    @model_validator(mode="after")
    def validate_production_settings(self) -> "Settings":
        if self.environment == "production" and self.email_delivery != "resend":
            raise ValueError("production requires EMAIL_DELIVERY=resend")
        if self.email_delivery == "resend" and (
            not self.resend_api_key or not self.email_from
        ):
            raise ValueError("Resend delivery requires RESEND_API_KEY and EMAIL_FROM")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
