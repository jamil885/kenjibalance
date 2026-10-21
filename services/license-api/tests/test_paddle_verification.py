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
