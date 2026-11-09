"""Paddle checkout tests use mock HTTP: no actual payment links are created."""
from datetime import UTC, datetime
from urllib.parse import urlencode
from uuid import uuid4

import httpx
import pytest

from app.models.license import License
from app.security.hashing import email_hash, license_key_hash
from app.services.paddle_checkout import PaddleCheckoutClient, PaddleCheckoutError


def configured(settings):
    return settings.model_copy(update={
        "environment": "development",
        "licensing_provider": "paddle",
        "paddle_sandbox": True,
        "paddle_checkout_enabled": True,
        "paddle_api_key": "pdl_sdbx_apikey_test_only",
        "paddle_checkout_allowed_host": "checkout.example.com",
        "paddle_main_price_id": "pri_main_test",
        "paddle_extra_device_price_id": "pri_extra_test",
        "license_key_pepper": "paddle-checkout-pepper-for-tests",
    })


def fake_http(record, *, host="checkout.example.com"):
    def reply(request):
        record.append((request.url.host, request.url.path, __import__("json").loads(request.content)))
        url = "https://" + host + "/pay?" + urlencode({"_ptxn": "txn_checkout_test"})
        return httpx.Response(201, json={
            "data": {"id": "txn_checkout_test", "checkout": {"url": url}}
        })
    return httpx.Client(transport=httpx.MockTransport(reply))


def test_checkout_disabled_by_default(settings):
    cfg = configured(settings).model_copy(update={"paddle_checkout_enabled": False})
    with pytest.raises(PaddleCheckoutError, match="disabled"):
        PaddleCheckoutClient(cfg).base_checkout()


def test_base_checkout_uses_only_configured_price(settings):
    calls = []
    url = PaddleCheckoutClient(configured(settings), fake_http(calls)).base_checkout()
    assert url.startswith("https://checkout.example.com/")
    assert calls[0][0] == "sandbox-api.paddle.com"
    assert calls[0][1] == "/transactions"
    assert calls[0][2]["items"] == [{"price_id": "pri_main_test", "quantity": 1}]
    assert calls[0][2]["custom_data"] == {"purpose": "main"}


def test_unapproved_checkout_domain_is_rejected(settings):
    calls = []
    with pytest.raises(PaddleCheckoutError, match="approved payment host"):
        PaddleCheckoutClient(
            configured(settings), fake_http(calls, host="other.example.com")
        ).base_checkout()


def active_license(db, cfg, *, key="KB-checkout-test-license"):
    now = datetime.now(UTC)
    row = License(
        id=uuid4(), provider="paddle", provider_license_id="txn_base_checkout",
        provider_order_id="txn_base_checkout", provider_license_key_ciphertext="encrypted",
        license_key_hash=license_key_hash(cfg.license_key_pepper, key),
        email_hash=email_hash(cfg.email_hash_pepper, "buyer@example.com"),
        product="kenjibalance", generation=1, base_device_limit=2,
        extra_device_slots=0, status="ACTIVE", created_at=now, updated_at=now,
    )
    db.add(row)
    db.commit()
    return row, key


def test_extra_device_checkout_attaches_licensed_target(db, settings):
    cfg = configured(settings)
    row, key = active_license(db, cfg)
    calls = []
    PaddleCheckoutClient(cfg, fake_http(calls)).extra_device_checkout(
        db, email="buyer@example.com", license_key=key
    )
    body = calls[0][2]
    assert body["items"] == [{"price_id": "pri_extra_test", "quantity": 1}]
    assert body["custom_data"] == {
        "purpose": "extra_device", "license_id": str(row.id),
    }


@pytest.mark.parametrize("email,key", [
    ("other@example.com", "KB-checkout-test-license"),
    ("buyer@example.com", "wrong-license-key"),
])
def test_reject_extra_device_for_wrong_owner_or_key(db, settings, email, key):
    cfg = configured(settings)
    active_license(db, cfg)
    calls = []
    with pytest.raises(PaddleCheckoutError, match="not found"):
        PaddleCheckoutClient(cfg, fake_http(calls)).extra_device_checkout(
            db, email=email, license_key=key
        )
    assert calls == []


@pytest.mark.parametrize("live_processing,execute,delivery,adjustments", [
    (False, True, True, True),
    (True, False, True, True),
    (True, True, False, True),
    (True, True, True, False),
])
def test_live_checkout_requires_complete_fulfillment(settings, live_processing, execute, delivery, adjustments):
    cfg = configured(settings).model_copy(update={
        "environment": "production",
        "paddle_sandbox": False,
        "paddle_api_key": "pdl_live_apikey_test_only",
        "paddle_live_processing_enabled": live_processing,
        "paddle_worker_http_execute_enabled": execute,
        "paddle_worker_http_delivery_enabled": delivery,
        "paddle_worker_http_adjustments_enabled": adjustments,
    })
    calls = []
    with pytest.raises(PaddleCheckoutError, match="Live fulfillment is not enabled"):
        PaddleCheckoutClient(cfg, fake_http(calls)).base_checkout()
    assert calls == []


def test_live_checkout_allows_fulfillment_enabled(settings):
    cfg = configured(settings).model_copy(update={
        "environment": "production",
        "paddle_sandbox": False,
        "paddle_api_key": "pdl_live_apikey_test_only",
        "paddle_live_processing_enabled": True,
        "paddle_worker_http_execute_enabled": True,
        "paddle_worker_http_delivery_enabled": True,
        "paddle_worker_http_adjustments_enabled": True,
        "database_url": "postgresql+psycopg://tester:secret@ep-test.neon.tech/neondb",
        "paddle_live_database_host": "ep-test.neon.tech",
        "paddle_webhook_secret": "paddle-live-webhook-test-secret",
        "paddle_main_product_id": "pro_test_main",
        "paddle_extra_device_product_id": "pro_test_extra",
        "license_encryption_key": "test-only-encryption-key",
    })
    calls = []
    PaddleCheckoutClient(cfg, fake_http(calls)).base_checkout()
    assert calls[0][0] == "api.paddle.com"


@pytest.mark.parametrize("db_url", [
    "postgresql+psycopg://tester:secret@127.0.0.1:5432/neondb",
    "postgresql+psycopg://tester:secret@ep-test.neon.tech/kenjibalance_paddle_test",
    "postgresql+psycopg://tester:secret@ep-test.neon.tech/neondb_copy",
])
def test_live_checkout_rejects_nonisolated_database_before_api_call(settings, db_url):
    cfg = configured(settings).model_copy(update={
        "environment": "production",
        "paddle_sandbox": False,
        "database_url": db_url,
        "paddle_api_key": "pdl_live_apikey_test_only",
        "paddle_webhook_secret": "paddle-live-webhook-test-secret",
        "paddle_live_processing_enabled": True,
        "paddle_worker_http_execute_enabled": True,
        "paddle_worker_http_delivery_enabled": True,
        "paddle_worker_http_adjustments_enabled": True,
        "paddle_main_product_id": "pro_test_main",
        "paddle_extra_device_product_id": "pro_test_extra",
        "license_encryption_key": "test-only-encryption-key",
    })
    calls = []
    with pytest.raises(PaddleCheckoutError, match="environment is not ready"):
        PaddleCheckoutClient(cfg, fake_http(calls)).base_checkout()
    assert calls == []
