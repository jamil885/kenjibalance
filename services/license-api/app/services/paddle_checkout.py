"""Create Paddle one-time payment links; never activate a license or device."""
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models.license import License
from app.services.paddle_environment import require_paddle_purchase_environment
from app.security.hashing import email_hash, license_key_hash


class PaddleCheckoutError(ValueError):
    pass


class PaddleCheckoutClient:
    def __init__(self, settings: Settings, client: httpx.Client | None = None):
        self.settings = settings
        self.client = client or httpx.Client(timeout=15.0)

    def _require_checkout(self) -> None:
        s = self.settings
        if not s.paddle_checkout_enabled:
            raise PaddleCheckoutError("Paddle checkout is disabled")
        if s.licensing_provider != "paddle":
            raise PaddleCheckoutError("Paddle checkout requires Paddle provider")
        if s.environment == "production":
            if s.paddle_sandbox or not s.paddle_api_key or not s.paddle_api_key.startswith("pdl_live_apikey_"):
                raise PaddleCheckoutError("Paddle Live checkout configuration is invalid")
            # A Live transaction may charge a customer. Require fulfillment gates.
            if not (
                s.paddle_live_processing_enabled
                and s.paddle_worker_http_execute_enabled
                and s.paddle_worker_http_delivery_enabled
                and s.paddle_worker_http_adjustments_enabled
            ):
                raise PaddleCheckoutError("Paddle Live fulfillment is not enabled")
            try:
                require_paddle_purchase_environment(s)
            except ValueError as exc:
                raise PaddleCheckoutError("Paddle Live environment is not ready") from exc
        elif s.environment == "development":
            if not s.paddle_sandbox or not s.paddle_api_key or not s.paddle_api_key.startswith("pdl_sdbx_apikey_"):
                raise PaddleCheckoutError("Paddle Sandbox checkout configuration is invalid")
        else:
            raise PaddleCheckoutError("Paddle checkout is unavailable in this environment")
        if not s.paddle_checkout_allowed_host:
            raise PaddleCheckoutError("approved Paddle checkout host is not configured")

    def _create(self, price_id: str, custom_data: dict) -> str:
        self._require_checkout()
        if not price_id.startswith("pri_"):
            raise PaddleCheckoutError("invalid Paddle catalog price")
        base = "https://sandbox-api.paddle.com" if self.settings.paddle_sandbox else "https://api.paddle.com"
        try:
            response = self.client.post(
                base + "/transactions",
                headers={
                    "Authorization": f"Bearer {self.settings.paddle_api_key}",
                    "Paddle-Version": "1",
                    "Accept": "application/json",
                    "Content-Type": "application/json",
                },
                json={
                    "items": [{"price_id": price_id, "quantity": 1}],
                    "collection_mode": "automatic",
                    "custom_data": custom_data,
                },
            )
            response.raise_for_status()
            data = response.json()["data"]
            txn_id = data["id"]
            url = data["checkout"]["url"]
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            raise PaddleCheckoutError("Paddle could not create a checkout") from exc

        if not isinstance(txn_id, str) or not txn_id.startswith("txn_"):
            raise PaddleCheckoutError("invalid Paddle transaction response")
        if not isinstance(url, str):
            raise PaddleCheckoutError("Paddle did not return a checkout URL")
        parts = urlsplit(url)
        allowed = self.settings.paddle_checkout_allowed_host
        if (
            parts.scheme != "https"
            or parts.hostname != allowed
            or parts.username is not None
            or parts.password is not None
            or parts.port not in (None, 443)
            or txn_id not in parse_qs(parts.query).get("_ptxn", [])
        ):
            raise PaddleCheckoutError("Paddle checkout URL is not on the approved payment host")
        return url

    def base_checkout(self) -> str:
        return self._create(self.settings.paddle_main_price_id, {"purpose": "main"})

    def extra_device_checkout(self, db: Session, *, email: str, license_key: str) -> str:
        self._require_checkout()
        if not self.settings.license_key_pepper:
            raise PaddleCheckoutError("license key verification is not configured")
        digest = license_key_hash(self.settings.license_key_pepper, license_key)
        license_row = db.scalar(
            select(License).where(
                License.license_key_hash == digest,
                License.provider == "paddle",
                License.status == "ACTIVE",
            )
        )
        if (
            license_row is None
            or license_row.email_hash != email_hash(self.settings.email_hash_pepper, email)
        ):
            raise PaddleCheckoutError("active Paddle license not found for this email")
        return self._create(
            self.settings.paddle_extra_device_price_id,
            {"purpose": "extra_device", "license_id": str(UUID(str(license_row.id)))},
        )
