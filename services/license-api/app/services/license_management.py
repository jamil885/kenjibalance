import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.models.device import Device
from app.models.license import License
from app.models.license_management import LicenseManagementVerification
from app.security.hashing import device_hash, email_hash, license_key_hash, otp_hash, secure_compare
from app.security.signing import InvalidSignedToken, TokenSigner
from app.services.email import EmailSender
from app.services.license_crypto import LicenseKeyCipher
from app.services.lemonsqueezy import LemonSqueezyClient, ProviderError, ProviderRejected
from app.services.licenses import LicenseError, LicenseInvalid, ProviderUnavailable


class ManagementVerificationInvalid(LicenseError):
    code = "LICENSE_MANAGEMENT_INVALID"
    http_status = 400


class ManagementCooldown(LicenseError):
    code = "VERIFICATION_COOLDOWN"
    http_status = 429


class ManagementAttemptsExceeded(LicenseError):
    code = "VERIFICATION_ATTEMPTS_EXCEEDED"
    http_status = 429


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class LicenseManagementService:
    def __init__(
        self,
        db: Session,
        settings: Settings,
        signer: TokenSigner,
        email_sender: EmailSender,
        client: LemonSqueezyClient | None = None,
    ) -> None:
        if not settings.license_key_pepper or not settings.license_encryption_key:
            raise LicenseInvalid("paid licensing secrets are not configured")
        self.db = db
        self.settings = settings
        self.signer = signer
        self.email_sender = email_sender
        self.client = client or LemonSqueezyClient(settings)
        self.cipher = LicenseKeyCipher(settings.license_encryption_key)

    def _license(self, email: str, license_key: str) -> License:
        key_hash = license_key_hash(self.settings.license_key_pepper or "", license_key)
        row = self.db.scalar(select(License).where(License.license_key_hash == key_hash))
        if (
            row is None
            or row.status != "ACTIVE"
            or row.email_hash != email_hash(self.settings.email_hash_pepper, email)
        ):
            raise LicenseInvalid("license was not found for this purchase email")
        return row

    def request_code(
        self,
        *,
        email: str,
        license_key: str,
        device_digest_value: str,
    ) -> tuple[uuid.UUID, int]:
        now = utcnow()
        license_row = self._license(email, license_key)
        email_digest = email_hash(self.settings.email_hash_pepper, email)
        device_digest_hmac = device_hash(
            self.settings.device_hash_pepper,
            device_digest_value,
        )
        latest = self.db.scalar(
            select(LicenseManagementVerification)
            .where(
                LicenseManagementVerification.license_id == license_row.id,
                LicenseManagementVerification.device_hash == device_digest_hmac,
                LicenseManagementVerification.verified_at.is_(None),
            )
            .order_by(LicenseManagementVerification.created_at.desc())
            .limit(1)
        )
        if latest is not None:
            elapsed = (now - as_utc(latest.created_at)).total_seconds()
            if elapsed < self.settings.otp_resend_cooldown_seconds:
                raise ManagementCooldown("wait before requesting another verification code")
            latest.expires_at = now

        verification_id = uuid.uuid4()
        code = f"{secrets.randbelow(1_000_000):06d}"
        row = LicenseManagementVerification(
            id=verification_id,
            license_id=license_row.id,
            email_hash=email_digest,
            device_hash=device_digest_hmac,
            otp_hash=otp_hash(self.settings.otp_pepper, str(verification_id), code),
            attempts=0,
            expires_at=now + timedelta(minutes=self.settings.otp_ttl_minutes),
            verified_at=None,
            created_at=now,
        )
        self.db.add(row)
        self.db.commit()
        try:
            self.email_sender.send_license_management_code(email, code)
        except Exception:
            self.db.delete(row)
            self.db.commit()
            raise
        return verification_id, self.settings.otp_ttl_minutes * 60

    def verify_code(
        self,
        *,
        verification_id: uuid.UUID,
        email: str,
        device_digest_value: str,
        code: str,
    ) -> tuple[str, datetime]:
        now = utcnow()
        row = self.db.get(LicenseManagementVerification, verification_id)
        if row is None or row.verified_at is not None or as_utc(row.expires_at) <= now:
            raise ManagementVerificationInvalid("verification request is invalid or expired")
        if row.attempts >= self.settings.otp_max_attempts:
            raise ManagementAttemptsExceeded("too many verification attempts")

        expected_email = email_hash(self.settings.email_hash_pepper, email)
        expected_device = device_hash(self.settings.device_hash_pepper, device_digest_value)
        if row.email_hash != expected_email or row.device_hash != expected_device:
            raise ManagementVerificationInvalid("verification does not match this device")

        expected_code = otp_hash(self.settings.otp_pepper, str(verification_id), code)
        if not secure_compare(expected_code, row.otp_hash):
            row.attempts += 1
            self.db.commit()
            if row.attempts >= self.settings.otp_max_attempts:
                raise ManagementAttemptsExceeded("too many verification attempts")
            raise ManagementVerificationInvalid("verification code is invalid")

        expires_at = now + timedelta(minutes=self.settings.license_management_ttl_minutes)
        row.verified_at = now
        self.db.commit()
        token = self.signer.sign(
            {
                "schema": 1,
                "type": "license_management",
                "license_id": str(row.license_id),
                "device_digest": device_digest_value.lower(),
                "issued_at": now.isoformat(),
                "expires_at": expires_at.isoformat(),
            }
        )
        return token, expires_at

    def _session_license(self, session: str, device_digest_value: str) -> License:
        try:
            payload = self.signer.verify(session)
            if payload.get("schema") != 1 or payload.get("type") != "license_management":
                raise ManagementVerificationInvalid("management session is invalid")
            if payload.get("device_digest") != device_digest_value.lower():
                raise ManagementVerificationInvalid("management session belongs to another device")
            expires_at = datetime.fromisoformat(str(payload["expires_at"]))
            if as_utc(expires_at) <= utcnow():
                raise ManagementVerificationInvalid("management session has expired")
            license_id = uuid.UUID(str(payload["license_id"]))
        except (InvalidSignedToken, KeyError, ValueError) as exc:
            raise ManagementVerificationInvalid("management session is invalid") from exc
        row = self.db.get(License, license_id)
        if row is None or row.status != "ACTIVE":
            raise LicenseInvalid("license is not active")
        return row

    def list_devices(self, *, session: str, device_digest_value: str) -> list[Device]:
        license_row = self._session_license(session, device_digest_value)
        return list(
            self.db.scalars(
                select(Device)
                .where(Device.license_id == license_row.id, Device.status == "ACTIVE")
                .order_by(Device.activated_at.asc())
            )
        )

    def deactivate_device(
        self,
        *,
        session: str,
        device_digest_value: str,
        device_id: uuid.UUID,
    ) -> list[Device]:
        license_row = self._session_license(session, device_digest_value)
        device = self.db.get(Device, device_id)
        if device is None or device.license_id != license_row.id or device.status != "ACTIVE":
            raise LicenseInvalid("selected device is not active for this license")
        if license_row.provider == "lemonsqueezy":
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
        elif license_row.provider not in {"paddle", "owner"}:
            raise LicenseInvalid("unsupported license provider")
        now = utcnow()
        device.status = "DEACTIVATED"
        device.deactivated_at = now
        device.last_seen_at = now
        self.db.commit()
        return self.list_devices(session=session, device_digest_value=device_digest_value)
