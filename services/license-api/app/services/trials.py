import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.models.email_verification import EmailVerification
from app.models.trial import Trial
from app.security.hashing import (
    device_hash,
    email_hash,
    otp_hash,
    secure_compare,
)
from app.security.signing import InvalidSignedToken, TokenSigner
from app.services.email import EmailSender


class TrialError(Exception):
    code = "TRIAL_ERROR"
    http_status = 400


class TrialNotEligible(TrialError):
    code = "TRIAL_NOT_ELIGIBLE"
    http_status = 409


class VerificationCooldown(TrialError):
    code = "VERIFICATION_COOLDOWN"
    http_status = 429


class VerificationInvalid(TrialError):
    code = "VERIFICATION_INVALID"
    http_status = 400


class VerificationAttemptsExceeded(TrialError):
    code = "VERIFICATION_ATTEMPTS_EXCEEDED"
    http_status = 429


class TrialExpired(TrialError):
    code = "TRIAL_EXPIRED"
    http_status = 403


@dataclass(frozen=True)
class CodeRequestResult:
    verification_id: uuid.UUID
    expires_in_seconds: int


@dataclass(frozen=True)
class LeaseResult:
    trial: Trial
    lease_expires_at: datetime
    lease: str


def utcnow() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class TrialService:
    def __init__(
        self,
        db: Session,
        settings: Settings,
        email_sender: EmailSender,
        signer: TokenSigner,
    ) -> None:
        self.db = db
        self.settings = settings
        self.email_sender = email_sender
        self.signer = signer

    def _hashes(self, email: str, device_digest: str) -> tuple[bytes, bytes]:
        return (
            email_hash(self.settings.email_hash_pepper, email),
            device_hash(self.settings.device_hash_pepper, device_digest),
        )

    def _existing_trial_for_identity(
        self,
        email_value: bytes,
        device_value: bytes,
        now: datetime,
    ) -> Trial | None:
        matches = list(
            self.db.scalars(
                select(Trial).where(
                    or_(Trial.email_hash == email_value, Trial.device_hash == device_value)
                )
            )
        )
        if not matches:
            return None

        exact: Trial | None = None
        for trial in matches:
            if trial.email_hash == email_value and trial.device_hash == device_value:
                exact = trial
            else:
                raise TrialNotEligible(
                    "this email or device has already used a KenjiBalance trial"
                )

        if exact is None:
            raise TrialNotEligible("this email or device has already used a KenjiBalance trial")
        if exact.status == "ACTIVE" and as_utc(exact.expires_at) > now:
            return exact
        if exact.status == "ACTIVE":
            exact.status = "EXPIRED"
            exact.updated_at = now
            self.db.commit()
        raise TrialNotEligible("this KenjiBalance trial has already ended")

    def request_code(self, email: str, device_digest: str) -> CodeRequestResult:
        now = utcnow()
        email_value, device_value = self._hashes(email, device_digest)
        self._existing_trial_for_identity(email_value, device_value, now)

        latest = self.db.scalar(
            select(EmailVerification)
            .where(
                EmailVerification.email_hash == email_value,
                EmailVerification.device_hash == device_value,
                EmailVerification.verified_at.is_(None),
            )
            .order_by(EmailVerification.created_at.desc())
            .limit(1)
        )
        if latest is not None:
            elapsed = (now - as_utc(latest.created_at)).total_seconds()
            if elapsed < self.settings.otp_resend_cooldown_seconds:
                raise VerificationCooldown("wait before requesting another verification code")
            # A resend invalidates the previous code so only one OTP can be active.
            latest.expires_at = now

        verification_id = uuid.uuid4()
        code = f"{secrets.randbelow(1_000_000):06d}"
        expires_at = now + timedelta(minutes=self.settings.otp_ttl_minutes)
        row = EmailVerification(
            id=verification_id,
            email_hash=email_value,
            device_hash=device_value,
            otp_hash=otp_hash(self.settings.otp_pepper, str(verification_id), code),
            attempts=0,
            expires_at=expires_at,
            verified_at=None,
            created_at=now,
        )
        self.db.add(row)
        self.db.commit()

        try:
            self.email_sender.send_trial_code(email, code)
        except Exception:
            self.db.delete(row)
            self.db.commit()
            raise

        return CodeRequestResult(
            verification_id=verification_id,
            expires_in_seconds=self.settings.otp_ttl_minutes * 60,
        )

    def start_trial(
        self,
        verification_id: uuid.UUID,
        email: str,
        device_digest: str,
        code: str,
    ) -> LeaseResult:
        now = utcnow()
        email_value, device_value = self._hashes(email, device_digest)

        verification = self.db.get(EmailVerification, verification_id)
        if verification is None:
            raise VerificationInvalid("verification request not found")
        if verification.verified_at is not None:
            raise VerificationInvalid("verification request has already been used")
        if as_utc(verification.expires_at) <= now:
            raise VerificationInvalid("verification code has expired")
        if verification.attempts >= self.settings.otp_max_attempts:
            raise VerificationAttemptsExceeded("too many verification attempts")
        if verification.email_hash != email_value or verification.device_hash != device_value:
            raise VerificationInvalid("verification request does not match this email and device")

        expected = otp_hash(self.settings.otp_pepper, str(verification_id), code)
        if not secure_compare(expected, verification.otp_hash):
            verification.attempts += 1
            self.db.commit()
            if verification.attempts >= self.settings.otp_max_attempts:
                raise VerificationAttemptsExceeded("too many verification attempts")
            raise VerificationInvalid("verification code is invalid")

        existing_trial = self._existing_trial_for_identity(email_value, device_value, now)

        verification.verified_at = now
        if existing_trial is not None:
            self.db.commit()
            return self._issue_lease(existing_trial, now, device_digest)

        trial = Trial(
            email_hash=email_value,
            device_hash=device_value,
            started_at=now,
            expires_at=now + timedelta(days=self.settings.trial_duration_days),
            status="ACTIVE",
            created_at=now,
            updated_at=now,
        )
        self.db.add(trial)
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise TrialNotEligible(
                "this email or device has already used a KenjiBalance trial"
            ) from exc
        self.db.refresh(trial)
        return self._issue_lease(trial, now, device_digest)

    def refresh_trial(self, lease: str, device_digest: str) -> LeaseResult:
        now = utcnow()
        try:
            payload = self.signer.verify(lease)
        except InvalidSignedToken as exc:
            raise VerificationInvalid("trial lease is invalid") from exc

        if payload.get("type") != "trial" or payload.get("schema") != 1:
            raise VerificationInvalid("trial lease is invalid")

        try:
            trial_id = uuid.UUID(str(payload["trial_id"]))
        except (KeyError, ValueError) as exc:
            raise VerificationInvalid("trial lease is invalid") from exc

        trial = self.db.get(Trial, trial_id)
        if trial is None:
            raise VerificationInvalid("trial not found")

        expected_device_hash = device_hash(self.settings.device_hash_pepper, device_digest)
        if trial.device_hash != expected_device_hash:
            raise VerificationInvalid("trial lease belongs to another device")

        if trial.status != "ACTIVE" or as_utc(trial.expires_at) <= now:
            if trial.status != "EXPIRED":
                trial.status = "EXPIRED"
                trial.updated_at = now
                self.db.commit()
            raise TrialExpired("the KenjiBalance trial has ended")

        return self._issue_lease(trial, now, device_digest)

    def _issue_lease(self, trial: Trial, now: datetime, device_digest: str) -> LeaseResult:
        trial_expires_at = as_utc(trial.expires_at)
        lease_expires_at = min(
            now + timedelta(hours=self.settings.trial_lease_hours),
            trial_expires_at,
        )
        payload = {
            "schema": 1,
            "type": "trial",
            "trial_id": str(trial.id),
            "device_digest": device_digest.lower(),
            "issued_at": now.isoformat(),
            "trial_expires_at": trial_expires_at.isoformat(),
            "lease_expires_at": lease_expires_at.isoformat(),
        }
        return LeaseResult(
            trial=trial,
            lease_expires_at=lease_expires_at,
            lease=self.signer.sign(payload),
        )
