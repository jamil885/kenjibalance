"""End-to-end signed webhook -> independently verified Paddle refund -> local revocation.

Uses real HMAC and ORM, but a mocked Paddle HTTP API; never creates payments.
"""
import asyncio
import hashlib
import hmac
import json
import time
from datetime import UTC, datetime
from uuid import uuid4

import httpx
from sqlalchemy import select
from starlette.requests import Request

from app.api.webhooks import paddle_webhook
from app.models.device import Device
from app.models.license import License
from app.models.webhook_event import WebhookEvent
from app.services.paddle_refund_worker import process_queued_paddle_adjustments
from app.services.paddle_verification import PaddleVerificationClient


def seed(db):
    now = datetime.now(UTC)
    row = License(
        id=uuid4(), provider="paddle",
        provider_license_id="txn_signed_integration",
        provider_order_id="txn_signed_integration",
        provider_license_key_ciphertext="encrypted",
        license_key_hash=b"i" * 32, email_hash=b"j" * 32,
        product="kenjibalance", generation=1, base_device_limit=2,
        extra_device_slots=0, status="ACTIVE", created_at=now, updated_at=now,
    )
    device = Device(
        id=uuid4(), license_id=row.id,
        device_hash=b"k" * 32, installation_id=uuid4(),
        device_name="test-machine", platform="linux",
        device_token_hash=b"l" * 32, status="ACTIVE",
        activated_at=now, last_seen_at=now,
    )
    db.add_all((row, device))
    db.commit()
    return row, device


def deliver_signed_adjustment(db, cfg, *, event_id="evt_signed_integration", valid=True):
    raw = json.dumps({
        "event_id": event_id,
        "event_type": "adjustment.updated",
        "data": {
            "id": "adj_signed_integration",
            "transaction_id": "txn_signed_integration",
            "action": "refund",
            "type": "full",
            "status": "approved",
        },
    }).encode()
    ts = str(int(time.time()))
    digest = hmac.new(
        cfg.paddle_webhook_secret.encode(),
        ts.encode() + b":" + raw,
        hashlib.sha256,
    ).hexdigest()
    signature = f"ts={ts};h1={digest if valid else '0' * 64}"

    async def receive():
        return {"type": "http.request", "body": raw, "more_body": False}

    request = Request({
        "type": "http", "method": "POST", "path": "/v1/webhooks/paddle",
        "headers": [],
    }, receive=receive)
    return asyncio.run(paddle_webhook(
        request, db, cfg, paddle_signature=signature,
    ))


def paddle_api(cfg, *, status="approved", kind="full"):
    calls = []
    def response(request):
        calls.append(str(request.url))
        assert request.url.host == "sandbox-api.paddle.com"
        assert request.url.path == "/adjustments"
        assert request.url.params.get("transaction_id") == "txn_signed_integration"
        return httpx.Response(200, json={
            "data": [{
                "id": "adj_signed_integration", "transaction_id": "txn_signed_integration",
                "action": "refund", "type": kind, "status": status,
            }],
            "meta": {"pagination": {"has_more": False}},
        })
    verifier = PaddleVerificationClient(
        cfg, httpx.Client(transport=httpx.MockTransport(response))
    )
    return verifier, calls


def test_signed_webhook_refund_revokes_license_and_devices(db, settings):
    cfg = settings.model_copy(update={
        "environment": "development", "paddle_sandbox": True,
        "paddle_api_key": "pdl_sdbx_apikey_mock",
        "paddle_webhook_secret": "test-webhook-signature-secret",
    })
    license_row, device = seed(db)
    assert deliver_signed_adjustment(db, cfg) == {"status": "recorded"}
    event = db.scalar(select(WebhookEvent).where(WebhookEvent.provider == "paddle"))
    assert event.transaction_id == license_row.provider_order_id
    assert event.status == "RECEIVED"

    verifier, calls = paddle_api(cfg)
    assert process_queued_paddle_adjustments(db, cfg, verifier) == 1
    db.refresh(license_row)
    db.refresh(device)
    db.refresh(event)
    assert len(calls) == 1
    assert license_row.status == "REFUNDED"
    assert device.status == "REVOKED"
    assert event.status == "PROCESSED"
    assert deliver_signed_adjustment(db, cfg) == {"status": "duplicate"}
    assert process_queued_paddle_adjustments(db, cfg, verifier) == 0


def test_pending_signed_refund_is_held_without_revocation(db, settings):
    cfg = settings.model_copy(update={
        "environment": "development", "paddle_sandbox": True,
        "paddle_api_key": "pdl_sdbx_apikey_mock",
        "paddle_webhook_secret": "test-webhook-signature-secret",
    })
    license_row, device = seed(db)
    assert deliver_signed_adjustment(db, cfg) == {"status": "recorded"}
    verifier, _ = paddle_api(cfg, status="pending_approval")
    assert process_queued_paddle_adjustments(db, cfg, verifier) == 0
    db.refresh(license_row)
    db.refresh(device)
    assert license_row.status == "ACTIVE"
    assert device.status == "ACTIVE"
    event = db.scalar(select(WebhookEvent).where(WebhookEvent.provider == "paddle"))
    assert event.status == "REVIEW_REQUIRED"


def test_invalid_webhook_signature_cannot_enqueue_refund(db, settings):
    from fastapi import HTTPException
    import pytest

    cfg = settings.model_copy(update={
        "environment": "development", "paddle_sandbox": True,
        "paddle_api_key": "pdl_sdbx_apikey_mock",
        "paddle_webhook_secret": "test-webhook-signature-secret",
    })
    license_row, device = seed(db)
    with pytest.raises(HTTPException) as exc:
        deliver_signed_adjustment(db, cfg, valid=False)
    assert exc.value.status_code == 401
    assert db.scalar(select(WebhookEvent).where(WebhookEvent.provider == "paddle")) is None
    db.refresh(license_row)
    db.refresh(device)
    assert license_row.status == "ACTIVE"
    assert device.status == "ACTIVE"
