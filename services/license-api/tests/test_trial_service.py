from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.config import Settings
from app.security.signing import TokenSigner
from app.services.trials import (
    TrialExpired,
    TrialNotEligible,
    TrialService,
    VerificationInvalid,
)


DEVICE_A = "a" * 64
DEVICE_B = "b" * 64


class FakeEmailSender:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []

    def send_trial_code(self, recipient: str, code: str) -> None:
        self.messages.append((recipient, code))


@pytest.fixture
def sender() -> FakeEmailSender:
    return FakeEmailSender()


@pytest.fixture
def service(db: Session, settings: Settings, sender: FakeEmailSender) -> TrialService:
    return TrialService(db, settings, sender, TokenSigner(settings.signing_private_key_b64))


def start_trial(service: TrialService, sender: FakeEmailSender, email: str, device: str):
    requested = service.request_code(email, device)
    code = sender.messages[-1][1]
    return service.start_trial(requested.verification_id, email, device, code)


def test_trial_starts_and_returns_signed_lease(
    service: TrialService, sender: FakeEmailSender
) -> None:
    result = start_trial(service, sender, "user@example.com", DEVICE_A)
    assert result.trial.status == "ACTIVE"
    assert result.lease.startswith("kb1.")
    assert result.trial.expires_at > result.trial.started_at


def test_same_email_cannot_receive_second_trial(
    service: TrialService, sender: FakeEmailSender
) -> None:
    start_trial(service, sender, "user@example.com", DEVICE_A)
    with pytest.raises(TrialNotEligible):
        service.request_code("USER@example.com", DEVICE_B)


def test_same_device_cannot_receive_second_trial(
    service: TrialService, sender: FakeEmailSender
) -> None:
    start_trial(service, sender, "first@example.com", DEVICE_A)
    with pytest.raises(TrialNotEligible):
        service.request_code("second@example.com", DEVICE_A)



def test_same_identity_recovers_remaining_trial_without_reset(
    service: TrialService,
    sender: FakeEmailSender,
) -> None:
    first = start_trial(service, sender, "user@example.com", DEVICE_A)
    original_start = first.trial.started_at
    original_expiry = first.trial.expires_at

    requested = service.request_code("USER@example.com", DEVICE_A)
    code = sender.messages[-1][1]
    recovered = service.start_trial(
        requested.verification_id,
        "user@example.com",
        DEVICE_A,
        code,
    )

    assert recovered.trial.id == first.trial.id
    assert recovered.trial.started_at == original_start
    assert recovered.trial.expires_at == original_expiry


def test_expired_trial_cannot_be_recovered(
    service: TrialService,
    sender: FakeEmailSender,
    db: Session,
) -> None:
    first = start_trial(service, sender, "user@example.com", DEVICE_A)
    first.trial.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()

    with pytest.raises(TrialNotEligible):
        service.request_code("user@example.com", DEVICE_A)

def test_wrong_code_is_rejected(service: TrialService, sender: FakeEmailSender) -> None:
    requested = service.request_code("user@example.com", DEVICE_A)
    with pytest.raises(VerificationInvalid):
        service.start_trial(requested.verification_id, "user@example.com", DEVICE_A, "000000")


def test_lease_cannot_move_to_another_device(
    service: TrialService, sender: FakeEmailSender
) -> None:
    result = start_trial(service, sender, "user@example.com", DEVICE_A)
    with pytest.raises(VerificationInvalid):
        service.refresh_trial(result.lease, DEVICE_B)


def test_expired_trial_cannot_refresh(
    service: TrialService,
    sender: FakeEmailSender,
    db: Session,
) -> None:
    result = start_trial(service, sender, "user@example.com", DEVICE_A)
    result.trial.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    db.commit()

    with pytest.raises(TrialExpired):
        service.refresh_trial(result.lease, DEVICE_A)
    assert result.trial.status == "EXPIRED"
