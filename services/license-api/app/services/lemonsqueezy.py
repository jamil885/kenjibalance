from typing import Any

import httpx
from pydantic import BaseModel

from app.config import Settings


class ProviderError(RuntimeError):
    pass


class ProviderRejected(ProviderError):
    pass


class LemonLicenseKey(BaseModel):
    id: int | str
    status: str
    key: str | None = None
    activation_limit: int | None = None
    activation_usage: int = 0
    created_at: str | None = None
    expires_at: str | None = None


class LemonInstance(BaseModel):
    id: str
    name: str | None = None
    created_at: str | None = None


class LemonMeta(BaseModel):
    store_id: int
    order_id: int | None = None
    order_item_id: int | None = None
    product_id: int
    variant_id: int
    customer_id: int | None = None
    customer_email: str


class LemonActivationResponse(BaseModel):
    activated: bool
    error: str | None = None
    license_key: LemonLicenseKey
    instance: LemonInstance | None = None
    meta: LemonMeta


class LemonValidationResponse(BaseModel):
    valid: bool
    error: str | None = None
    license_key: LemonLicenseKey
    instance: LemonInstance | None = None
    meta: LemonMeta


class LemonDeactivationResponse(BaseModel):
    deactivated: bool
    error: str | None = None
    license_key: LemonLicenseKey
    meta: LemonMeta


class LemonSqueezyClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.client = httpx.Client(timeout=15.0)

    def _license_post(self, action: str, data: dict[str, str]) -> dict[str, Any]:
        response = self.client.post(
            f"https://api.lemonsqueezy.com/v1/licenses/{action}",
            headers={"Accept": "application/json"},
            data=data,
        )
        try:
            payload = response.json()
        except ValueError:
            payload = {}
        if response.status_code >= 400:
            if isinstance(payload, dict) and payload.get("license_key") and payload.get("meta"):
                return payload
            message = payload.get("error") if isinstance(payload, dict) else None
            message = message or response.text
            if 400 <= response.status_code < 500:
                raise ProviderRejected(f"Lemon Squeezy rejected the license: {message}")
            raise ProviderError(f"Lemon Squeezy license API error: {message}")
        return payload

    def activate(self, license_key: str, instance_name: str) -> LemonActivationResponse:
        return LemonActivationResponse.model_validate(
            self._license_post(
                "activate",
                {"license_key": license_key, "instance_name": instance_name},
            )
        )

    def validate(self, license_key: str, instance_id: str) -> LemonValidationResponse:
        return LemonValidationResponse.model_validate(
            self._license_post(
                "validate",
                {"license_key": license_key, "instance_id": instance_id},
            )
        )

    def deactivate(self, license_key: str, instance_id: str) -> LemonDeactivationResponse:
        return LemonDeactivationResponse.model_validate(
            self._license_post(
                "deactivate",
                {"license_key": license_key, "instance_id": instance_id},
            )
        )

    def _admin_headers(self) -> dict[str, str]:
        if not self.settings.lemonsqueezy_api_key:
            raise ProviderError("LEMONSQUEEZY_API_KEY is not configured")
        return {
            "Accept": "application/vnd.api+json",
            "Content-Type": "application/vnd.api+json",
            "Authorization": f"Bearer {self.settings.lemonsqueezy_api_key}",
        }

    def _update_license_key(
        self,
        provider_license_id: str,
        attributes: dict[str, Any],
    ) -> None:
        response = self.client.patch(
            f"https://api.lemonsqueezy.com/v1/license-keys/{provider_license_id}",
            headers=self._admin_headers(),
            json={
                "data": {
                    "type": "license-keys",
                    "id": provider_license_id,
                    "attributes": attributes,
                }
            },
        )
        if response.status_code >= 400:
            raise ProviderError(f"could not update license key: {response.text}")

    def update_activation_limit(self, provider_license_id: str, limit: int) -> None:
        self._update_license_key(
            provider_license_id,
            {"activation_limit": limit},
        )

    def set_license_disabled(self, provider_license_id: str, disabled: bool) -> None:
        self._update_license_key(
            provider_license_id,
            {"disabled": disabled},
        )


    def create_base_checkout(self, *, email: str | None = None) -> str:
        settings = self.settings
        if not settings.lemonsqueezy_store_id or not settings.lemonsqueezy_variant_id:
            raise ProviderError("KenjiBalance checkout is not configured")
        attributes: dict[str, Any] = {
            "test_mode": settings.lemonsqueezy_test_mode,
            "product_options": {
                "enabled_variants": [settings.lemonsqueezy_variant_id],
            },
        }
        if email:
            attributes["checkout_data"] = {"email": email}
        if settings.checkout_redirect_url:
            attributes["product_options"]["redirect_url"] = settings.checkout_redirect_url
        response = self.client.post(
            "https://api.lemonsqueezy.com/v1/checkouts",
            headers=self._admin_headers(),
            json={
                "data": {
                    "type": "checkouts",
                    "attributes": attributes,
                    "relationships": {
                        "store": {"data": {"type": "stores", "id": str(settings.lemonsqueezy_store_id)}},
                        "variant": {"data": {"type": "variants", "id": str(settings.lemonsqueezy_variant_id)}},
                    },
                }
            },
        )
        if response.status_code >= 400:
            raise ProviderError(f"could not create checkout: {response.text}")
        try:
            return str(response.json()["data"]["attributes"]["url"])
        except (KeyError, TypeError) as exc:
            raise ProviderError("checkout response did not contain a URL") from exc

    def create_extra_device_checkout(self, *, license_id: str, email: str) -> str:
        settings = self.settings
        if not settings.lemonsqueezy_store_id or not settings.lemonsqueezy_extra_device_variant_id:
            raise ProviderError("extra-device checkout is not configured")

        attributes: dict[str, Any] = {
            "test_mode": settings.lemonsqueezy_test_mode,
            "custom_price": settings.extra_device_price_minor,
            "product_options": {
                "enabled_variants": [settings.lemonsqueezy_extra_device_variant_id],
            },
            "checkout_options": {
                "discount": False,
            },
            "checkout_data": {
                "email": email,
                "custom": {
                    "purpose": "extra_device",
                    "license_id": license_id,
                    "quantity": 1,
                },
            },
        }
        if settings.checkout_redirect_url:
            attributes["product_options"]["redirect_url"] = settings.checkout_redirect_url

        response = self.client.post(
            "https://api.lemonsqueezy.com/v1/checkouts",
            headers=self._admin_headers(),
            json={
                "data": {
                    "type": "checkouts",
                    "attributes": attributes,
                    "relationships": {
                        "store": {
                            "data": {
                                "type": "stores",
                                "id": str(settings.lemonsqueezy_store_id),
                            }
                        },
                        "variant": {
                            "data": {
                                "type": "variants",
                                "id": str(settings.lemonsqueezy_extra_device_variant_id),
                            }
                        },
                    },
                }
            },
        )
        if response.status_code >= 400:
            raise ProviderError(f"could not create checkout: {response.text}")
        payload = response.json()
        try:
            return str(payload["data"]["attributes"]["url"])
        except (KeyError, TypeError) as exc:
            raise ProviderError("checkout response did not contain a URL") from exc
