"""No network or payments: verification checks with simulated Paddle replies."""
from uuid import uuid4

import httpx
import pytest

from app.services.paddle_verification import PaddleVerificationClient, PaddleVerificationError


TARGET = str(uuid4())


def fake_paddle(extra=None):
    txn = {
        "id": "txn_addon_test", "status": "completed", "subscription_id": None,
        "customer_id": "ctm_addon_test",
        "custom_data": {"purpose": "extra_device", "license_id": TARGET},
        "items": [{"quantity": 1, "price": {
            "id": "pri_01m5x9mc4vxgwftjqs7k7cht9b",
            "product_id": "pro_01m5x9k5enkexc8dnayr5zayfk",
            "billing_cycle": None,
            "unit_price": {"amount": "5000", "currency_code": "USD"},
        }}],
    }
    if extra:
        for key, value in extra.items():
            if key == "item_price":
                txn["items"][0]["price"].update(value)
            else:
                txn[key] = value

    def respond(req):
        if req.url.path == "/transactions/txn_addon_test":
            return httpx.Response(200, json={"data": txn})
        if req.url.path == "/customers/ctm_addon_test":
            return httpx.Response(200, json={"data": {
                "id": "ctm_addon_test", "email": "buyer@example.com"
            }})
        return httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(respond))


def verifier(settings, changes=None):
    cfg = settings.model_copy(update={
        "paddle_api_key": "placeholder",
        "paddle_extra_device_price_id": "pri_01m5x9mc4vxgwftjqs7k7cht9b",
        "paddle_extra_device_product_id": "pro_01m5x9k5enkexc8dnayr5zayfk",
    })
    return PaddleVerificationClient(cfg, fake_paddle(changes))


def test_valid_extra_device_purchase(settings):
    assert verifier(settings).verify_extra_device_purchase("txn_addon_test") == (
        "txn_addon_test", "buyer@example.com", TARGET,
    )


@pytest.mark.parametrize("changes", [
    {"status": "paid"},
    {"subscription_id": "sub_example"},
    {"items": []},
    {"items": [{"quantity": 2, "price": {}}]},
    {"item_price": {"id": "pri_wrong"}},
    {"item_price": {"product_id": "pro_wrong"}},
    {"item_price": {"billing_cycle": {"interval": "month"}}},
    {"item_price": {"unit_price": {"amount": "15000", "currency_code": "USD"}}},
    {"custom_data": {"purpose": "main", "license_id": TARGET}},
    {"custom_data": {"purpose": "extra_device", "license_id": "not-a-uuid"}},
])
def test_rejects_invalid_addon_purchases(settings, changes):
    with pytest.raises(PaddleVerificationError):
        verifier(settings, changes).verify_extra_device_purchase("txn_addon_test")


@pytest.mark.parametrize("price_id,expected", [
    ("pri_01m5x9ebshg481jxas9tt2jyzx", "main"),
    ("pri_01m5x9mc4vxgwftjqs7k7cht9b", "extra_device"),
])
def test_classifies_verified_paddle_prices(settings, price_id, expected):
    cfg = settings.model_copy(update={
        "paddle_api_key": "placeholder",
        "paddle_main_price_id": "pri_01m5x9ebshg481jxas9tt2jyzx",
        "paddle_extra_device_price_id": "pri_01m5x9mc4vxgwftjqs7k7cht9b",
    })
    client = fake_paddle({"item_price": {"id": price_id}})
    assert PaddleVerificationClient(cfg, client).purchase_kind("txn_addon_test") == expected


def test_unknown_price_cannot_be_classified(settings):
    cfg = settings.model_copy(update={"paddle_api_key": "placeholder"})
    with pytest.raises(PaddleVerificationError, match="not recognized"):
        PaddleVerificationClient(
            cfg, fake_paddle({"item_price": {"id": "pri_unknown"}})
        ).purchase_kind("txn_addon_test")
