"""Locally managed device activation for trusted local KenjiBalance licenses.

Paddle licenses require verified payment before activation. Owner licenses are
issued internally and are active without a provider purchase.
"""
import secrets
import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models.device import Device
from app.models.license import License
from app.security.hashing import device_hash, email_hash
from app.security.signing import TokenSigner
from app.services.licenses import DeviceLimitReached, LicenseInvalid, token_hash


def utcnow() -> datetime:
    return datetime.now(UTC)


class LocalDeviceService:
    def __init__(self, db: Session, settings: Settings, signer: TokenSigner):
        self.db, self.settings, self.signer = db, settings, signer

    def _active(self, row: License) -> list[Device]:
        return list(self.db.scalars(select(Device).where(
            Device.license_id == row.id, Device.status == "ACTIVE"
        ).order_by(Device.activated_at.asc())))

    def _response(self, row: License, device: Device, digest: str, token: str) -> dict:
        return {
            "status": "LICENSE_ACTIVE",
            "license_id": row.id,
            "device_id": device.id,
            "device_token": token,
            "device_limit": row.effective_device_limit,
            "active_devices": len(self._active(row)),
            "certificate": self.signer.sign({
                "schema": 1, "type": "license", "product": "kenjibalance",
                "generation": row.generation, "license_id": str(row.id),
                "device_id": str(device.id), "device_digest": digest.lower(),
                "issued_at": utcnow().isoformat(), "license_type": "perpetual",
            }),
        }

    def activate(self, row: License, *, email: str, device_digest_value: str,
                 installation_id: uuid.UUID, device_name: str, platform: str) -> dict:
        if row.provider not in {"paddle", "owner"} or row.status != "ACTIVE":
            raise LicenseInvalid("local license is not active")
        if row.email_hash != email_hash(self.settings.email_hash_pepper, email):
            raise LicenseInvalid("license email does not match")
        digest = device_hash(self.settings.device_hash_pepper, device_digest_value)
        row = self.db.scalar(select(License).where(License.id == row.id).with_for_update())
        if row is None or row.provider not in {"paddle", "owner"} or row.status != "ACTIVE":
            raise LicenseInvalid("local license is not active")
        device = self.db.scalar(select(Device).where(
            Device.license_id == row.id, Device.device_hash == digest,
        ))
        active = self._active(row)
        if (device is None or device.status != "ACTIVE") and len(active) >= row.effective_device_limit:
            raise DeviceLimitReached("this license has reached its device limit", data={
                "active": len(active), "limit": row.effective_device_limit,
                "devices": [{"id": str(d.id), "name": d.device_name, "platform": d.platform}
                            for d in active],
            })
        token = secrets.token_urlsafe(32)
        now = utcnow()
        if device is None:
            device = Device(
                license_id=row.id, device_hash=digest, installation_id=installation_id,
                provider_instance_id=None, device_name=device_name, platform=platform,
                device_token_hash=token_hash(token), status="ACTIVE",
                activated_at=now, last_seen_at=now, deactivated_at=None,
            )
            self.db.add(device)
        else:
            device.installation_id = installation_id
            device.device_name = device_name
            device.platform = platform
            device.device_token_hash = token_hash(token)
            device.status = "ACTIVE"
            device.last_seen_at = now
            device.deactivated_at = None
            if device.activated_at is None:
                device.activated_at = now
        self.db.flush()
        self.db.commit()
        return self._response(row, device, device_digest_value, token)

    def validate(self, device: Device, *, device_digest_value: str) -> dict:
        if device.status != "ACTIVE" or device.device_hash != device_hash(
            self.settings.device_hash_pepper, device_digest_value
        ):
            raise LicenseInvalid("device token is invalid")
        row = self.db.get(License, device.license_id)
        if row is None or row.provider not in {"paddle", "owner"} or row.status != "ACTIVE":
            raise LicenseInvalid("local license is not active")
        token = secrets.token_urlsafe(32)
        device.device_token_hash = token_hash(token)
        device.last_seen_at = utcnow()
        self.db.commit()
        return self._response(row, device, device_digest_value, token)

    def deactivate(self, device: Device, *, device_digest_value: str) -> None:
        if device.status != "ACTIVE" or device.device_hash != device_hash(
            self.settings.device_hash_pepper, device_digest_value
        ):
            raise LicenseInvalid("device token is invalid")
        row = self.db.get(License, device.license_id)
        if row is None or row.provider not in {"paddle", "owner"} or row.status != "ACTIVE":
            raise LicenseInvalid("local license is not active")
        device.status = "DEACTIVATED"
        device.deactivated_at = utcnow()
        device.last_seen_at = utcnow()
        self.db.commit()


# Backwards-compatible import for existing Paddle call sites and tests.
PaddleDeviceService = LocalDeviceService
