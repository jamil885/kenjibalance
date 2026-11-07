from cryptography.fernet import Fernet
import pytest

from app.services.paddle_delivery import register_paddle_delivery
from app.services.paddle_issuance import create_pending_paddle_license
from app.services.paddle_delivery_review import resolve_confirmed_nitrosend_delivery


class VerifiedPaddle:
    def verify_main_purchase(self, transaction_id):
        return transaction_id, "buyer@example.com"

    def verify_no_refund(self, transaction_id):
        return None


def prepare_review_delivery(db, settings):
    cfg = settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "email_delivery": "nitrosend",
        "nitrosend_api_key": "test-nitrosend-key",
        "nitrosend_from": "hello@kenjinexa.nitrosend.net",
        "license_key_pepper": "test-review-pepper-very-long",
        "license_encryption_key": Fernet.generate_key().decode(),
    })
    license_row, _ = create_pending_paddle_license(
        db, transaction_id="txn_review_delivery",
        email="buyer@example.com",
        email_pepper=cfg.email_hash_pepper,
        license_pepper=cfg.license_key_pepper,
        encryption_key=cfg.license_encryption_key,
    )
    license_row.status = "ACTIVE"
    db.commit()
    delivery, _ = register_paddle_delivery(db, cfg, VerifiedPaddle(), "txn_review_delivery")
    delivery.status = "REVIEW_REQUIRED"
    db.commit()
    return delivery


def allow_isolated_sandbox_execution(monkeypatch, settings):
    # The DB fixture is SQLite; the guard validates the configured target URL,
    # while the ORM operations continue to use the isolated test fixture.
    cfg = settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "database_url": (
            "postgresql+psycopg://kenji:kenji@127.0.0.1:5432/"
            "kenjibalance_paddle_test"
        ),
        "licensing_provider": "paddle",
        "email_delivery": "nitrosend",
    })
    monkeypatch.setattr(
        "app.services.paddle_delivery_review.get_settings",
        lambda: cfg,
    )


def test_delivery_review_is_read_only_without_execute(db, settings):
    delivery = prepare_review_delivery(db, settings)
    result = resolve_confirmed_nitrosend_delivery(
        db, str(delivery.id),
        provider_message_id="msg_confirmed_123",
        evidence_reference="Nitrosend support case NS-123",
        reviewed_by="operator@example.com",
    )
    assert result == "VERIFIED_READ_ONLY"
    db.refresh(delivery)
    assert delivery.status == "REVIEW_REQUIRED"
    assert delivery.provider_message_id is None
    assert delivery.reviewed_at is None


def test_delivery_review_marks_sent_with_audit_evidence(db, settings, monkeypatch):
    allow_isolated_sandbox_execution(monkeypatch, settings)
    delivery = prepare_review_delivery(db, settings)
    result = resolve_confirmed_nitrosend_delivery(
        db, str(delivery.id),
        provider_message_id="msg_confirmed_123",
        evidence_reference="Nitrosend support case NS-123",
        reviewed_by="operator@example.com",
        execute=True,
    )
    assert result == "RESOLVED_CONFIRMED_SENT"
    db.refresh(delivery)
    assert delivery.status == "SENT"
    assert delivery.provider_message_id == "msg_confirmed_123"
    assert delivery.sent_at is not None
    assert delivery.reviewed_at is not None
    assert delivery.reviewed_by == "operator@example.com"
    assert delivery.review_reference == "Nitrosend support case NS-123"
    assert delivery.review_outcome == "CONFIRMED_SENT"


def test_delivery_review_rejects_execution_outside_sandbox(db, settings, monkeypatch):
    delivery = prepare_review_delivery(db, settings)
    unsafe_settings = settings.model_copy(update={
        "environment": "production",
        "paddle_sandbox": False,
        "licensing_provider": "paddle",
        "email_delivery": "nitrosend",
    })
    monkeypatch.setattr(
        "app.services.paddle_delivery_review.get_settings",
        lambda: unsafe_settings,
    )

    with pytest.raises(ValueError, match="restricted to Paddle Sandbox"):
        resolve_confirmed_nitrosend_delivery(
            db, str(delivery.id),
            provider_message_id="msg_confirmed_123",
            evidence_reference="Nitrosend support case NS-123",
            reviewed_by="operator@example.com",
            execute=True,
        )

    db.refresh(delivery)
    assert delivery.status == "REVIEW_REQUIRED"
    assert delivery.provider_message_id is None
    assert delivery.reviewed_at is None


def test_delivery_review_never_requeues_or_resends(db, settings, monkeypatch):
    allow_isolated_sandbox_execution(monkeypatch, settings)
    delivery = prepare_review_delivery(db, settings)
    resolve_confirmed_nitrosend_delivery(
        db, str(delivery.id),
        provider_message_id="msg_confirmed_123",
        evidence_reference="Nitrosend support case NS-123",
        reviewed_by="operator@example.com",
        execute=True,
    )
    with pytest.raises(ValueError, match="only REVIEW_REQUIRED"):
        resolve_confirmed_nitrosend_delivery(
            db, str(delivery.id),
            provider_message_id="msg_confirmed_123",
            evidence_reference="Nitrosend support case NS-123",
            reviewed_by="operator@example.com",
            execute=True,
        )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"provider_message_id": "", "evidence_reference": "case", "reviewed_by": "op"},
        {"provider_message_id": "msg", "evidence_reference": "", "reviewed_by": "op"},
        {"provider_message_id": "msg", "evidence_reference": "case", "reviewed_by": ""},
    ],
)
def test_delivery_review_requires_complete_evidence(db, settings, kwargs, monkeypatch):
    allow_isolated_sandbox_execution(monkeypatch, settings)
    delivery = prepare_review_delivery(db, settings)
    values = {
        "provider_message_id": "msg",
        "evidence_reference": "case",
        "reviewed_by": "op",
    }
    values.update(kwargs)
    with pytest.raises(ValueError):
        resolve_confirmed_nitrosend_delivery(db, str(delivery.id), **values, execute=True)
