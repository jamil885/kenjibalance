"""Signed Paddle adjustment events must retain their transaction link for later processing."""
import asyncio
import json

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from starlette.requests import Request

from app.api import webhooks
from app.models.webhook_event import WebhookEvent


def post_event(db, settings, monkeypatch, event_type, data):
    monkeypatch.setattr(webhooks, "verify_paddle_signature", lambda *args: True)
    payload = json.dumps({
        "event_id": "evt_adjustment_test",
        "event_type": event_type,
        "data": data,
    }).encode()
    async def receive():
        return {"type": "http.request", "body": payload, "more_body": False}
    req = Request({"type": "http", "method": "POST", "path": "/v1/webhooks/paddle",
                   "headers": []}, receive=receive)
    cfg = settings.model_copy(update={"paddle_webhook_secret": "testing-only"})
    return asyncio.run(webhooks.paddle_webhook(req, db, cfg, paddle_signature="signed"))


@pytest.mark.parametrize("event_type", ["adjustment.created", "adjustment.updated"])
def test_adjustment_stores_transaction_id(db, settings, monkeypatch, event_type):
    assert post_event(db, settings, monkeypatch, event_type, {
        "id": "adj_refund_test", "transaction_id": "txn_affected_test",
        "action": "refund", "status": "approved",
    }) == {"status": "recorded"}
    row = db.scalar(select(WebhookEvent).where(WebhookEvent.provider == "paddle"))
    assert row.event_type == event_type
    assert row.transaction_id == "txn_affected_test"
    assert row.status == "RECEIVED"


def test_adjustment_rejects_missing_transaction_id(db, settings, monkeypatch):
    with pytest.raises(HTTPException) as exc:
        post_event(db, settings, monkeypatch, "adjustment.created", {
            "id": "adj_refund_test", "action": "refund",
        })
    assert exc.value.status_code == 400
    assert db.scalar(select(WebhookEvent.id)) is None


def test_adjustment_duplicate_remains_idempotent(db, settings, monkeypatch):
    data = {"id": "adj_refund_test", "transaction_id": "txn_affected_test"}
    assert post_event(db, settings, monkeypatch, "adjustment.created", data)["status"] == "recorded"
    assert post_event(db, settings, monkeypatch, "adjustment.created", data)["status"] == "duplicate"
    assert len(list(db.scalars(select(WebhookEvent)))) == 1
