"""End-to-end signed Paddle webhook -> worker -> prepared license delivery."""
import hashlib
import hmac
import json
import time

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.config import get_settings
from app.db.session import get_db
from app.main import app
from app.models.license import License
from app.models.license_delivery import LicenseDelivery
from app.models.webhook_event import WebhookEvent
from app.services.paddle_event_delivery import process_queued_purchase_deliveries


class FakePaddleVerifier:
    """Provider verifier double: no external Paddle calls in this integration test."""

    def purchase_kind(self, transaction_id):
        assert transaction_id == "txn_webhook_worker_e2e"
        return "main"

    def verify_main_purchase(self, transaction_id):
        assert transaction_id == "txn_webhook_worker_e2e"
        return transaction_id, "buyer@example.com"

    def verify_no_refund(self, transaction_id):
        assert transaction_id == "txn_webhook_worker_e2e"
        return None


def test_signed_webhook_is_processed_once_into_active_license_and_prepared_delivery(
    db, settings
):
    cfg = settings.model_copy(update={
        "environment": "development",
        "paddle_sandbox": True,
        "paddle_webhook_secret": "paddle-webhook-worker-e2e-test-secret",
        "license_key_pepper": "paddle-webhook-worker-license-pepper",
        "license_encryption_key": Fernet.generate_key().decode("ascii"),
    })

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_settings] = lambda: cfg
    try:
        payload = {
            "event_id": "evt_webhook_worker_e2e_001",
            "event_type": "transaction.completed",
            "data": {"id": "txn_webhook_worker_e2e", "status": "completed"},
        }
        raw = json.dumps(payload, separators=(",", ":")).encode()
        timestamp = str(int(time.time()))
        digest = hmac.new(
            cfg.paddle_webhook_secret.encode(),
            timestamp.encode() + b":" + raw,
            hashlib.sha256,
        ).hexdigest()
        signature = f"ts={timestamp};h1={digest}"

        with TestClient(app) as client:
            response = client.post(
                "/v1/webhooks/paddle",
                content=raw,
                headers={
                    "Content-Type": "application/json",
                    "Paddle-Signature": signature,
                },
            )

        assert response.status_code == 200
        assert response.json() == {"status": "recorded"}

        event = db.scalar(select(WebhookEvent).where(
            WebhookEvent.provider == "paddle",
            WebhookEvent.dedupe_key == payload["event_id"],
        ))
        assert event is not None
        assert event.status == "RECEIVED"
        assert event.transaction_id == "txn_webhook_worker_e2e"

        verifier = FakePaddleVerifier()
        assert process_queued_purchase_deliveries(db, cfg, verifier) == 1

        db.refresh(event)
        assert event.status == "PROCESSED"
        license_rows = db.scalars(select(License).where(
            License.provider == "paddle",
            License.provider_order_id == "txn_webhook_worker_e2e",
        )).all()
        delivery_rows = db.scalars(select(LicenseDelivery)).all()
        assert len(license_rows) == 1
        assert license_rows[0].status == "ACTIVE"
        assert len(delivery_rows) == 1
        assert delivery_rows[0].license_id == license_rows[0].id
        assert delivery_rows[0].status == "PREPARED"
        assert delivery_rows[0].provider_message_id is None
        assert delivery_rows[0].sent_at is None

        # A second worker pass must not recreate the license or delivery.
        assert process_queued_purchase_deliveries(db, cfg, verifier) == 0
        assert len(db.scalars(select(License).where(
            License.provider == "paddle",
            License.provider_order_id == "txn_webhook_worker_e2e",
        )).all()) == 1
        assert len(db.scalars(select(LicenseDelivery)).all()) == 1
    finally:
        app.dependency_overrides.pop(get_db, None)
        app.dependency_overrides.pop(get_settings, None)
