import hashlib
import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.models.device import Device
from app.models.license import License
from app.models.purchase import LicensePurchase
from app.models.webhook_event import WebhookEvent
from app.security.hashing import device_hash, email_hash, license_key_hash, normalize_email
from app.security.signing import TokenSigner
from app.services.license_crypto import LicenseKeyCipher
from app.services.lemonsqueezy import (
    LemonMeta,
    LemonSqueezyClient,
    ProviderError,
    ProviderRejected,
)


class LicenseError(Exception):
    code = "LICENSE_ERROR"
    http_status = 400

    def __init__(self, message: str, *, data: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.data = data or {}


class LicenseInvalid(LicenseError):
    code = "LICENSE_INVALID"
    http_status = 403


class DeviceLimitReached(LicenseError):
    code = "DEVICE_LIMIT_REACHED"
    http_status = 409


class ProviderUnavailable(LicenseError):
    code = "LICENSE_PROVIDER_UNAVAILABLE"
    http_status = 503


class LicenseConfigurationError(LicenseError):
    code = "LICENSE_CONFIGURATION_ERROR"
    http_status = 503


def utcnow() -> datetime:
    return datetime.now(UTC)


def token_hash(value: str) -> bytes:
    return hashlib.sha256(value.encode("utf-8")).digest()


class LicenseService:
    def __init__(
        self,
        db: Session,
        settings: Settings,
        signer: TokenSigner,
        client: LemonSqueezyClient | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.signer = signer
        self.client = client or LemonSqueezyClient(settings)
        if not settings.license_key_pepper or not settings.license_encryption_key:
            raise LicenseConfigurationError("paid licensing secrets are not configured")
        self.license_key_pepper = settings.license_key_pepper
        self.cipher = LicenseKeyCipher(settings.license_encryption_key)

    def _validate_meta(self, meta: LemonMeta, email: str) -> None:
        settings = self.settings
        if (
            meta.store_id != settings.lemonsqueezy_store_id
            or meta.product_id != settings.lemonsqueezy_product_id
            or meta.variant_id != settings.lemonsqueezy_variant_id
        ):
            raise LicenseInvalid("the license does not belong to KenjiBalance")
        if normalize_email(meta.customer_email) != normalize_email(email):
            raise LicenseInvalid("the purchase email does not match this license")
        if meta.order_id is not None and self._refund_event_exists(str(meta.order_id)):
            raise LicenseInvalid("this purchase has been fully refunded")

    def _license_by_key(self, key: str) -> License | None:
        digest = license_key_hash(self.license_key_pepper, key)
        return self.db.scalar(select(License).where(License.license_key_hash == digest))

    def _refund_event_exists(self, provider_order_id: str) -> bool:
        event = self.db.scalar(
            select(WebhookEvent.id)
            .where(
                WebhookEvent.provider == "lemonsqueezy",
                WebhookEvent.dedupe_key == f"refund:{provider_order_id}",
                WebhookEvent.status == "PROCESSED",
            )
            .limit(1)
        )
        return event is not None

    def _active_devices(self, license_id: uuid.UUID) -> list[Device]:
        return list(
            self.db.scalars(
                select(Device)
                .where(Device.license_id == license_id, Device.status == "ACTIVE")
                .order_by(Device.activated_at.asc())
            )
        )

    def _limit_error(
        self,
        license_row: License | None,
        provider_limit: int | None = None,
    ) -> DeviceLimitReached:
        devices = self._active_devices(license_row.id) if license_row else []
        limit = license_row.effective_device_limit if license_row else (provider_limit or 2)
        return DeviceLimitReached(
            "this license has reached its device limit",
            data={
                "active": len(devices),
                "limit": limit,
                "devices": [
                    {"id": str(device.id), "name": device.device_name, "platform": device.platform}
                    for device in devices
                ],
            },
        )

    def _issue_access(
        self,
        license_row: License,
        device: Device,
        device_digest_value: str,
        device_token: str,
    ) -> dict[str, Any]:
        payload = {
            "schema": 1,
            "type": "license",
            "product": "kenjibalance",
            "generation": license_row.generation,
            "license_id": str(license_row.id),
            "device_id": str(device.id),
            "device_digest": device_digest_value.lower(),
            "issued_at": utcnow().isoformat(),
            "license_type": "perpetual",
        }
        return {
            "status": "LICENSE_ACTIVE",
            "license_id": license_row.id,
            "device_id": device.id,
            "device_token": device_token,
            "certificate": self.signer.sign(payload),
            "device_limit": license_row.effective_device_limit,
            "active_devices": len(self._active_devices(license_row.id)),
        }

    def _rotate_device_token(self, device: Device) -> str:
        token = secrets.token_urlsafe(32)
        device.device_token_hash = token_hash(token)
        device.last_seen_at = utcnow()
        return token

    def activate(
        self,
        *,
        email: str,
        license_key: str,
        device_digest_value: str,
        installation_id: uuid.UUID,
        device_name: str,
        platform: str,
    ) -> dict[str, Any]:
        email_digest = email_hash(self.settings.email_hash_pepper, email)
        device_digest_hmac = device_hash(self.settings.device_hash_pepper, device_digest_value)
        existing_license = self._license_by_key(license_key)

        if existing_license is not None and existing_license.provider in {"paddle", "owner"}:
            from app.services.paddle_devices import PaddleDeviceService
            return PaddleDeviceService(self.db, self.settings, self.signer).activate(
                existing_license, email=email, device_digest_value=device_digest_value,
                installation_id=installation_id, device_name=device_name, platform=platform,
            )

        if license_key.startswith("KB-") and existing_license is None:
            raise LicenseInvalid("license was not found")

        if existing_license is not None:
            if existing_license.email_hash != email_digest or existing_license.status != "ACTIVE":
                raise LicenseInvalid("license is not active for this customer")

            existing_device = self.db.scalar(
                select(Device).where(
                    Device.license_id == existing_license.id,
                    Device.device_hash == device_digest_hmac,
                )
            )
            if existing_device is not None and existing_device.status == "ACTIVE":
                try:
                    validation = self.client.validate(
                        self.cipher.decrypt(existing_license.provider_license_key_ciphertext),
                        existing_device.provider_instance_id or "",
                    )
                except ProviderError as exc:
                    raise ProviderUnavailable(str(exc)) from exc
                if not validation.valid:
                    raise LicenseInvalid(validation.error or "license instance is not valid")
                self._validate_meta(validation.meta, email)
                token = self._rotate_device_token(existing_device)
                existing_device.installation_id = installation_id
                existing_device.device_name = device_name
                existing_device.platform = platform
                self.db.commit()
                return self._issue_access(
                    existing_license,
                    existing_device,
                    device_digest_value,
                    token,
                )

            if len(self._active_devices(existing_license.id)) >= existing_license.effective_device_limit:
                raise self._limit_error(existing_license)

        try:
            activation = self.client.activate(license_key, f"{device_name.strip()} ({platform})")
        except ProviderRejected as exc:
            raise LicenseInvalid(str(exc)) from exc
        except ProviderError as exc:
            raise ProviderUnavailable(str(exc)) from exc

        if not activation.activated or activation.instance is None:
            error = activation.error or "license activation failed"
            if "activation limit" in error.casefold():
                raise self._limit_error(existing_license, activation.license_key.activation_limit)
            raise LicenseInvalid(error)

        try:
            self._validate_meta(activation.meta, email)
            if activation.license_key.expires_at is not None:
                raise LicenseInvalid("KenjiBalance requires a perpetual license")
            provider_limit = activation.license_key.activation_limit
            expected_limit = (
                existing_license.effective_device_limit if existing_license is not None else 2
            )
            if provider_limit != expected_limit:
                raise LicenseInvalid(
                    "KenjiBalance license activation limit is misconfigured"
                )
        except LicenseError:
            try:
                self.client.deactivate(license_key, activation.instance.id)
            except ProviderError:
                pass
            raise

        license_row = existing_license
        if license_row is None:
            license_row = License(
                provider="lemonsqueezy",
                provider_license_id=str(activation.license_key.id),
                provider_order_id=(
                    str(activation.meta.order_id)
                    if activation.meta.order_id is not None
                    else None
                ),
                provider_license_key_ciphertext=self.cipher.encrypt(license_key),
                license_key_hash=license_key_hash(self.license_key_pepper, license_key),
                email_hash=email_digest,
                product="kenjibalance",
                generation=1,
                base_device_limit=2,
                extra_device_slots=max(0, provider_limit - 2),
                status="ACTIVE",
                created_at=utcnow(),
                updated_at=utcnow(),
            )
            self.db.add(license_row)
            self.db.flush()
        elif license_row.provider_license_id != str(activation.license_key.id):
            try:
                self.client.deactivate(license_key, activation.instance.id)
            except ProviderError:
                pass
            raise LicenseInvalid("provider license identifier does not match local license")
        elif license_row.provider_order_id is None and activation.meta.order_id is not None:
            license_row.provider_order_id = str(activation.meta.order_id)

        token = secrets.token_urlsafe(32)
        device = self.db.scalar(
            select(Device).where(
                Device.license_id == license_row.id,
                Device.device_hash == device_digest_hmac,
            )
        )
        now = utcnow()
        if device is None:
            device = Device(
                license_id=license_row.id,
                device_hash=device_digest_hmac,
                installation_id=installation_id,
                provider_instance_id=activation.instance.id,
                device_name=device_name,
                platform=platform,
                device_token_hash=token_hash(token),
                status="ACTIVE",
                activated_at=now,
                last_seen_at=now,
                deactivated_at=None,
            )
            self.db.add(device)
        else:
            device.installation_id = installation_id
            device.provider_instance_id = activation.instance.id
            device.device_name = device_name
            device.platform = platform
            device.device_token_hash = token_hash(token)
            device.status = "ACTIVE"
            device.activated_at = now
            device.last_seen_at = now
            device.deactivated_at = None

        license_row.updated_at = now
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            try:
                self.client.deactivate(license_key, activation.instance.id)
            except ProviderError:
                pass
            raise LicenseInvalid("license activation conflicted with an existing record") from exc
        self.db.refresh(device)
        return self._issue_access(license_row, device, device_digest_value, token)

    def validate(self, *, device_token: str, device_digest_value: str) -> dict[str, Any]:
        device = self.db.scalar(
            select(Device).where(Device.device_token_hash == token_hash(device_token))
        )
        if device is None or device.status != "ACTIVE":
            raise LicenseInvalid("device activation was not found")
        expected_device = device_hash(self.settings.device_hash_pepper, device_digest_value)
        if device.device_hash != expected_device:
            raise LicenseInvalid("device token belongs to another device")

        license_row = self.db.get(License, device.license_id)
        if license_row is None or license_row.status != "ACTIVE":
            raise LicenseInvalid("license is not active")
        if license_row.provider in {"paddle", "owner"}:
            from app.services.paddle_devices import PaddleDeviceService
            return PaddleDeviceService(self.db, self.settings, self.signer).validate(
                device, device_digest_value=device_digest_value
            )

        try:
            validation = self.client.validate(
                self.cipher.decrypt(license_row.provider_license_key_ciphertext),
                device.provider_instance_id or "",
            )
        except ProviderRejected as exc:
            raise LicenseInvalid(str(exc)) from exc
        except ProviderError as exc:
            raise ProviderUnavailable(str(exc)) from exc
        if not validation.valid:
            license_row.status = "DISABLED"
            license_row.updated_at = utcnow()
            self.db.commit()
            raise LicenseInvalid(validation.error or "license is not valid")
        if (
            validation.meta.store_id != self.settings.lemonsqueezy_store_id
            or validation.meta.product_id != self.settings.lemonsqueezy_product_id
            or validation.meta.variant_id != self.settings.lemonsqueezy_variant_id
        ):
            raise LicenseInvalid("license metadata does not match KenjiBalance")
        if (
            email_hash(self.settings.email_hash_pepper, validation.meta.customer_email)
            != license_row.email_hash
        ):
            raise LicenseInvalid("license customer does not match local record")
        if validation.meta.order_id is not None:
            provider_order_id = str(validation.meta.order_id)
            if self._refund_event_exists(provider_order_id):
                license_row.status = "REFUNDED"
                license_row.updated_at = utcnow()
                self.db.commit()
                raise LicenseInvalid("this purchase has been fully refunded")
            if license_row.provider_order_id is None:
                license_row.provider_order_id = provider_order_id

        token = self._rotate_device_token(device)
        self.db.commit()
        return self._issue_access(license_row, device, device_digest_value, token)

    def deactivate(self, *, device_token: str, device_digest_value: str) -> None:
        device = self.db.scalar(
            select(Device).where(Device.device_token_hash == token_hash(device_token))
        )
        if device is None or device.status != "ACTIVE":
            raise LicenseInvalid("device activation was not found")
        expected_device = device_hash(self.settings.device_hash_pepper, device_digest_value)
        if device.device_hash != expected_device:
            raise LicenseInvalid("device token belongs to another device")

        license_row = self.db.get(License, device.license_id)
        if license_row is None:
            raise LicenseInvalid("license was not found")
        if license_row.provider in {"paddle", "owner"}:
            from app.services.paddle_devices import PaddleDeviceService
            PaddleDeviceService(self.db, self.settings, self.signer).deactivate(
                device, device_digest_value=device_digest_value
            )
            return
        try:
            result = self.client.deactivate(
                self.cipher.decrypt(license_row.provider_license_key_ciphertext),
                device.provider_instance_id or "",
            )
        except ProviderRejected as exc:
            raise LicenseInvalid(str(exc)) from exc
        except ProviderError as exc:
            raise ProviderUnavailable(str(exc)) from exc
        if not result.deactivated:
            raise LicenseInvalid(result.error or "device could not be deactivated")

        device.status = "DEACTIVATED"
        device.deactivated_at = utcnow()
        device.last_seen_at = utcnow()
        self.db.commit()

    def extra_device_checkout(self, *, email: str, license_key: str) -> str:
        license_row = self._license_by_key(license_key)
        if license_row is None or license_row.status != "ACTIVE":
            raise LicenseInvalid("license was not found")
        if license_row.provider != "lemonsqueezy":
            raise LicenseInvalid("extra-device purchases are not available for this license")
        if license_row.email_hash != email_hash(self.settings.email_hash_pepper, email):
            raise LicenseInvalid("purchase email does not match this license")
        try:
            return self.client.create_extra_device_checkout(
                license_id=str(license_row.id),
                email=email,
            )
        except ProviderRejected as exc:
            raise LicenseInvalid(str(exc)) from exc
        except ProviderError as exc:
            raise ProviderUnavailable(str(exc)) from exc

    def process_extra_device_order(self, payload: dict[str, Any]) -> None:
        meta = payload.get("meta") or {}
        custom = meta.get("custom_data") or {}
        if custom.get("purpose") != "extra_device":
            return

        data = payload.get("data") or {}
        order_id = str(data.get("id") or "")
        attributes = data.get("attributes") or {}
        item = attributes.get("first_order_item") or {}
        if order_id and self._refund_event_exists(order_id):
            return
        if (
            not order_id
            or attributes.get("status") != "paid"
            or attributes.get("store_id") != self.settings.lemonsqueezy_store_id
            or item.get("variant_id") != self.settings.lemonsqueezy_extra_device_variant_id
            or item.get("price") != self.settings.extra_device_price_minor
            or bool(item.get("test_mode")) != self.settings.lemonsqueezy_test_mode
        ):
            raise LicenseInvalid("extra-device order does not match the configured product")

        try:
            license_id = uuid.UUID(str(custom["license_id"]))
        except (KeyError, ValueError) as exc:
            raise LicenseInvalid("extra-device order is missing a valid license id") from exc

        if int(custom.get("quantity") or 0) != 1:
            raise LicenseInvalid("extra-device orders must add exactly one device")

        license_row = self.db.scalar(
            select(License).where(License.id == license_id).with_for_update()
        )
        if license_row is None or license_row.status != "ACTIVE":
            raise LicenseInvalid("target license was not found")
        if license_row.provider != "lemonsqueezy":
            raise LicenseInvalid("extra-device orders can only update Lemon Squeezy licenses")

        existing_event = self.db.scalar(
            select(WebhookEvent).where(
                WebhookEvent.provider == "lemonsqueezy",
                WebhookEvent.dedupe_key == f"order:{order_id}",
            )
        )
        if existing_event is not None:
            return

        now = utcnow()
        event = WebhookEvent(
            provider="lemonsqueezy",
            dedupe_key=f"order:{order_id}",
            event_type="order_created",
            status="RECEIVED",
            received_at=now,
            processed_at=None,
        )
        purchase = LicensePurchase(
            license_id=license_row.id,
            provider_order_id=order_id,
            provider_variant_id=str(item["variant_id"]),
            type="EXTRA_DEVICE",
            quantity=1,
            amount_minor=int(item["price"]),
            currency=str(attributes.get("currency") or "USD"),
            status="COMPLETED",
            created_at=now,
        )
        self.db.add(event)
        self.db.add(purchase)
        license_row.extra_device_slots += 1
        license_row.updated_at = now
        self.db.flush()

        try:
            self.client.update_activation_limit(
                license_row.provider_license_id,
                license_row.effective_device_limit,
            )
        except ProviderError as exc:
            self.db.rollback()
            raise ProviderUnavailable(str(exc)) from exc

        event.status = "PROCESSED"
        event.processed_at = utcnow()
        self.db.commit()

    def process_order_refund(self, payload: dict[str, Any]) -> None:
        data = payload.get("data") or {}
        order_id = str(data.get("id") or "")
        attributes = data.get("attributes") or {}
        fully_refunded = bool(attributes.get("refunded")) or attributes.get("status") == "refunded"
        if not order_id or not fully_refunded:
            return
        if (
            attributes.get("store_id") != self.settings.lemonsqueezy_store_id
            or bool(attributes.get("test_mode")) != self.settings.lemonsqueezy_test_mode
        ):
            raise LicenseInvalid("refund does not match the configured store")

        dedupe_key = f"refund:{order_id}"
        if self.db.scalar(
            select(WebhookEvent.id).where(
                WebhookEvent.provider == "lemonsqueezy",
                WebhookEvent.dedupe_key == dedupe_key,
            )
        ):
            return

        now = utcnow()
        event = WebhookEvent(
            provider="lemonsqueezy",
            dedupe_key=dedupe_key,
            event_type="order_refunded",
            status="RECEIVED",
            received_at=now,
            processed_at=None,
        )
        self.db.add(event)

        purchase = self.db.scalar(
            select(LicensePurchase)
            .where(LicensePurchase.provider_order_id == order_id)
            .with_for_update()
        )
        if purchase is not None and purchase.type == "EXTRA_DEVICE":
            license_row = self.db.scalar(
                select(License)
                .where(License.id == purchase.license_id)
                .with_for_update()
            )
            if license_row is not None and purchase.status != "REFUNDED":
                purchase.status = "REFUNDED"
                license_row.extra_device_slots = max(0, license_row.extra_device_slots - 1)
                license_row.updated_at = now

                active_devices = list(
                    self.db.scalars(
                        select(Device)
                        .where(
                            Device.license_id == license_row.id,
                            Device.status == "ACTIVE",
                        )
                        .order_by(Device.activated_at.desc())
                    )
                )
                overflow = max(0, len(active_devices) - license_row.effective_device_limit)
                for device in active_devices[:overflow]:
                    device.status = "REVOKED"
                    device.deactivated_at = now
                    device.last_seen_at = now

                try:
                    self.client.update_activation_limit(
                        license_row.provider_license_id,
                        license_row.effective_device_limit,
                    )
                except ProviderError as exc:
                    self.db.rollback()
                    raise ProviderUnavailable(str(exc)) from exc

        license_row = self.db.scalar(
            select(License)
            .where(License.provider_order_id == order_id)
            .with_for_update()
        )
        if license_row is not None and license_row.status != "REFUNDED":
            try:
                self.client.set_license_disabled(license_row.provider_license_id, True)
            except ProviderError as exc:
                self.db.rollback()
                raise ProviderUnavailable(str(exc)) from exc
            license_row.status = "REFUNDED"
            license_row.updated_at = now
            for device in self.db.scalars(
                select(Device).where(
                    Device.license_id == license_row.id,
                    Device.status == "ACTIVE",
                )
            ):
                device.status = "REVOKED"
                device.deactivated_at = now
                device.last_seen_at = now

        event.status = "PROCESSED"
        event.processed_at = utcnow()
        try:
            self.db.commit()
        except IntegrityError:
            # A duplicate webhook may win the unique dedupe race in another transaction.
            self.db.rollback()

