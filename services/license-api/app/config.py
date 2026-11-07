from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"
    database_url: str = "postgresql+psycopg://kenji:kenji@localhost:5432/kenji_license"

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        if value.startswith("postgres://"):
            return "postgresql+psycopg://" + value.removeprefix("postgres://")
        if value.startswith("postgresql://"):
            return "postgresql+psycopg://" + value.removeprefix("postgresql://")
        return value

    email_hash_pepper: str = Field(min_length=16)
    device_hash_pepper: str = Field(min_length=16)
    otp_pepper: str = Field(min_length=16)
    signing_private_key_b64: str = Field(min_length=20)

    license_key_pepper: str | None = None
    license_encryption_key: str | None = None

    licensing_provider: Literal["lemonsqueezy", "paddle"] = "lemonsqueezy"
    paddle_api_key: str | None = None
    paddle_webhook_secret: str | None = None
    paddle_sandbox: bool = True
    paddle_cloud_worker_enabled: bool = False  # Explicit opt-in for isolated Neon Sandbox worker
    paddle_checkout_enabled: bool = False  # Must be explicitly enabled after checkout E2E validation
    paddle_checkout_allowed_host: str | None = None  # Approved Paddle checkout link hostname
    paddle_live_processing_enabled: bool = False  # Separate opt-in; Live worker endpoints remain disabled
    paddle_live_database_name: str = "kenjibalance_paddle_prod"
    paddle_live_database_host: str | None = None  # Exact Neon hostname required for nondefault names
    paddle_worker_http_secret: str | None = Field(default=None, min_length=32)
    paddle_worker_http_execute_enabled: bool = False  # Must be explicitly enabled; never enables email delivery
    paddle_worker_http_delivery_enabled: bool = False
    paddle_worker_http_adjustments_enabled: bool = False  # Separate opt-in for verified refunds/disputes
    paddle_worker_http_reconcile_enabled: bool = False  # Separate operator-only opt-in
    paddle_main_product_id: str = "pro_01m5dze00fnh7drcyt8dpcp7gy"
    paddle_main_price_id: str = "pri_01m5dzg75gr2trh2nytgahrf93"
    paddle_extra_device_product_id: str | None = None
    paddle_extra_device_price_id: str = "pri_01m5dzkt763zextq3e4skat7ca"

    lemonsqueezy_api_key: str | None = None
    lemonsqueezy_webhook_secret: str | None = None
    lemonsqueezy_store_id: int | None = None
    lemonsqueezy_product_id: int | None = None
    lemonsqueezy_variant_id: int | None = None
    lemonsqueezy_extra_device_variant_id: int | None = None
    lemonsqueezy_test_mode: bool = True
    extra_device_price_minor: int = Field(default=5000, ge=1)
    checkout_redirect_url: str | None = None

    trial_duration_days: int = Field(default=14, ge=1, le=60)
    trial_lease_hours: int = Field(default=6, ge=1, le=24)
    otp_ttl_minutes: int = Field(default=10, ge=1, le=60)
    otp_max_attempts: int = Field(default=5, ge=1, le=20)
    otp_resend_cooldown_seconds: int = Field(default=60, ge=10, le=3600)
    license_management_ttl_minutes: int = Field(default=15, ge=5, le=60)

    email_delivery: Literal["console", "disabled", "resend", "nitrosend"] = "console"
    nitrosend_api_key: str | None = None
    nitrosend_from: str | None = None
    nitrosend_test_endpoint_enabled: bool = False  # Temporary one-shot test route; disabled by default
    nitrosend_test_http_secret: str | None = Field(default=None, min_length=32)
    resend_api_key: str | None = None
    email_from: str | None = None

    @model_validator(mode="after")
    def validate_production_settings(self) -> "Settings":
        if self.environment == "production" and self.email_delivery not in {"resend", "nitrosend"}:
            raise ValueError("production requires a transactional email provider")
        if self.email_delivery == "resend" and (
            not self.resend_api_key or not self.email_from
        ):
            raise ValueError("Resend delivery requires RESEND_API_KEY and EMAIL_FROM")
        if self.email_delivery == "nitrosend" and (
            not self.nitrosend_api_key or not self.nitrosend_from
        ):
            raise ValueError("Nitrosend delivery requires NITROSEND_API_KEY and NITROSEND_FROM")
        if self.environment == "production" and self.licensing_provider == "paddle":
            if self.paddle_sandbox:
                raise ValueError("Paddle production requires PADDLE_SANDBOX=false")
            if not self.paddle_api_key or not self.paddle_api_key.startswith("pdl_live_apikey_"):
                raise ValueError("Paddle production requires a Live API key")
            required_paddle = {
                "PADDLE_WEBHOOK_SECRET": self.paddle_webhook_secret,
                "PADDLE_MAIN_PRODUCT_ID": self.paddle_main_product_id,
                "PADDLE_MAIN_PRICE_ID": self.paddle_main_price_id,
                "PADDLE_EXTRA_DEVICE_PRODUCT_ID": self.paddle_extra_device_product_id,
                "PADDLE_EXTRA_DEVICE_PRICE_ID": self.paddle_extra_device_price_id,
                "LICENSE_KEY_PEPPER": self.license_key_pepper,
                "LICENSE_ENCRYPTION_KEY": self.license_encryption_key,
            }
            missing_paddle = [name for name, value in required_paddle.items() if not value]
            if missing_paddle:
                raise ValueError(f"missing Paddle production settings: {', '.join(missing_paddle)}")
        if self.environment == "production" and self.licensing_provider == "lemonsqueezy":
            required = {
                "LICENSE_KEY_PEPPER": self.license_key_pepper,
                "LICENSE_ENCRYPTION_KEY": self.license_encryption_key,
                "LEMONSQUEEZY_API_KEY": self.lemonsqueezy_api_key,
                "LEMONSQUEEZY_WEBHOOK_SECRET": self.lemonsqueezy_webhook_secret,
                "LEMONSQUEEZY_STORE_ID": self.lemonsqueezy_store_id,
                "LEMONSQUEEZY_PRODUCT_ID": self.lemonsqueezy_product_id,
                "LEMONSQUEEZY_VARIANT_ID": self.lemonsqueezy_variant_id,
                "LEMONSQUEEZY_EXTRA_DEVICE_VARIANT_ID": self.lemonsqueezy_extra_device_variant_id,
            }
            missing = [name for name, value in required.items() if value in (None, "")]
            if missing:
                raise ValueError(f"missing production licensing settings: {', '.join(missing)}")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
