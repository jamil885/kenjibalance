import httpx
import pytest

from app.services.paddle_verification import PaddleVerificationClient, PaddleVerificationError


def fake_client(*, status="completed", price_id="pri_01m5dzg75gr2trh2nytgahrf93", quantity=1, product_id="pro_01m5dze00fnh7drcyt8dpcp7gy", amount="15000"):
    def respond(request):
        if request.url.path.startswith("/transactions/"):
            return httpx.Response(200, json={"data": {
                "id": "txn_test123", "status": status, "subscription_id": None,
                "customer_id": "ctm_test123", "items": [{
                    "quantity": quantity, "price": {"id": price_id, "billing_cycle": None, "product_id": product_id, "unit_price": {"amount": amount, "currency_code": "USD"}}
                }],
            }})
        if request.url.path.startswith("/customers/"):
            return httpx.Response(200, json={"data": {
                "id": "ctm_test123", "email": "buyer@example.com"
            }})
        return httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(respond))


def verifier(settings, **kwargs):
    cfg = settings.model_copy(update={
        "paddle_api_key": "dummy-test-key",
        "paddle_main_price_id": "pri_01m5dzg75gr2trh2nytgahrf93",
        "paddle_extra_device_price_id": "pri_01m5dzkt763zextq3e4skat7ca",
    })
    return PaddleVerificationClient(cfg, fake_client(**kwargs))


def test_valid_completed_transaction(settings):
    assert verifier(settings).verify_main_purchase("txn_test123") == (
        "txn_test123", "buyer@example.com"
    )


@pytest.mark.parametrize("kwargs", [
    {"status": "paid"},
    {"status": "draft"},
    {"price_id": "pri_not_our_product"},
    {"quantity": 2},
    {"price_id": "pri_01m5dzkt763zextq3e4skat7ca", "product_id": "pro_01m5dzhngxvdxkfp1mma4ejz4k", "amount": "5000"},
    {"product_id": "pro_wrong"},
    {"amount": "5000"},
])
def test_reject_unapproved_purchases(settings, kwargs):
    with pytest.raises(PaddleVerificationError):
        verifier(settings, **kwargs).verify_main_purchase("txn_test123")


def test_cannot_verify_simulation_id(settings):
    with pytest.raises(PaddleVerificationError):
        verifier(settings).verify_main_purchase("ntfsimevt_123")


def test_requires_private_api_key(settings):
    with pytest.raises(PaddleVerificationError):
        PaddleVerificationClient(settings.model_copy(update={"paddle_api_key": None}))


def test_no_adjustments_permits_approval(settings):
    cfg = settings.model_copy(update={"paddle_api_key": "dummy-test-key"})
    def reply(request):
        return httpx.Response(200, json={"data": [], "meta": {"pagination": {"has_more": False}}})
    client = httpx.Client(transport=httpx.MockTransport(reply))
    PaddleVerificationClient(cfg, client).verify_no_refund("txn_test123")


@pytest.mark.parametrize("status", ["approved", "pending_approval"])
def test_refund_blocks_license_activation(settings, status):
    cfg = settings.model_copy(update={"paddle_api_key": "dummy-test-key"})
    def reply(request):
        return httpx.Response(200, json={
            "data": [{"transaction_id": "txn_test123", "action": "refund", "status": status}],
            "meta": {"pagination": {"has_more": False}},
        })
    client = httpx.Client(transport=httpx.MockTransport(reply))
    with pytest.raises(PaddleVerificationError, match="refund"):
        PaddleVerificationClient(cfg, client).verify_no_refund("txn_test123")


def test_adjustment_api_failure_blocks_activation(settings):
    cfg = settings.model_copy(update={"paddle_api_key": "dummy-test-key"})
    client = httpx.Client(transport=httpx.MockTransport(
        lambda req: httpx.Response(503)
    ))
    with pytest.raises(PaddleVerificationError):
        PaddleVerificationClient(cfg, client).verify_no_refund("txn_test123")


def test_live_catalog_product_and_price_are_verified(settings):
    """A Live transaction must match both the Live price and Live product."""
    live_product = "pro_01m5x9bva085jsj7camy5yqtdw"
    live_price = "pri_01m5x9ebshg481jxas9tt2jyzx"
    cfg = settings.model_copy(update={
        "paddle_sandbox": False,
        "paddle_main_product_id": live_product,
        "paddle_main_price_id": live_price,
        "paddle_api_key": "pdl_live_apikey_test_placeholder",
    })
    client = PaddleVerificationClient(cfg, fake_client(
        product_id=live_product, price_id=live_price
    ))
    assert client.verify_main_purchase("txn_test123") == (
        "txn_test123", "buyer@example.com"
    )


@pytest.mark.parametrize("overrides", [
    {"product_id": "pro_01m5dze00fnh7drcyt8dpcp7gy"},
    {"price_id": "pri_01m5dzg75gr2trh2nytgahrf93"},
    {"amount": "5000"},
])
def test_live_rejects_sandbox_or_wrong_catalog(settings, overrides):
    live_product = "pro_01m5x9bva085jsj7camy5yqtdw"
    live_price = "pri_01m5x9ebshg481jxas9tt2jyzx"
    cfg = settings.model_copy(update={
        "paddle_sandbox": False,
        "paddle_main_product_id": live_product,
        "paddle_main_price_id": live_price,
        "paddle_api_key": "pdl_live_apikey_test_placeholder",
    })
    item = {"product_id": live_product, "price_id": live_price, **overrides}
    with pytest.raises(PaddleVerificationError):
        PaddleVerificationClient(cfg, fake_client(**item)).verify_main_purchase(
            "txn_test123"
        )
