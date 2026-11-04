"""Signed Live webhook simulator events are inert; no payment or fulfillment."""
import asyncio
import hashlib
import hmac
import json
import time

import pytest
from fastapi import HTTPException
from sqlalchemy import select, func
from starlette.requests import Request

from app.api.webhooks import paddle_webhook
from app.models.webhook_event import WebhookEvent


def deliver(db, cfg, *, event_id="ntfsimevt_01abcdefghjkmnpqrstuvwxyz", signature_valid=True):
    raw = json.dumps({
        "event_id": event_id,
        "event_type": "transaction.completed",
        "data": {"id": "txn_should_never_be_fulfilled", "status": "completed"},
    }).encode()
    ts = str(int(time.time()))
    digest = hmac.new(cfg.paddle_webhook_secret.encode(), ts.encode() + b":" + raw, hashlib.sha256).hexdigest()
    signature = f"ts={ts};h1={digest if signature_valid else '0' * 64}"

    async def receive():
        return {"type": "http.request", "body": raw, "more_body": False}

    request = Request({
        "type": "http", "method": "POST", "path": "/v1/webhooks/paddle",
        "headers": [],
    }, receive=receive)
    return asyncio.run(paddle_webhook(request, db, cfg, paddle_signature=signature))


def test_signed_live_simulation_is_recorded_but_ignored(db, settings):
    cfg = settings.model_copy(update={
        "environment": "production",
        "paddle_sandbox": False,
        "paddle_webhook_secret": "paddle-live-simulation-test-signing-secret",
    })
    assert deliver(db, cfg) == {"status": "recorded"}
    event = db.scalar(select(WebhookEvent).where(WebhookEvent.provider == "paddle"))
    assert event.dedupe_key.startswith("ntfsimevt_")
    assert event.status == "IGNORED"
    assert event.transaction_id is None
    assert deliver(db, cfg) == {"status": "duplicate"}


def test_live_simulation_with_invalid_signature_is_rejected(db, settings):
    cfg = settings.model_copy(update={
        "environment": "production",
        "paddle_sandbox": False,
        "paddle_webhook_secret": "paddle-live-simulation-test-signing-secret",
    })
    with pytest.raises(HTTPException) as exc:
        deliver(db, cfg, signature_valid=False)
    assert exc.value.status_code == 401
    assert db.scalar(select(func.count()).select_from(WebhookEvent)) == 0
