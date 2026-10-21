import httpx
import pytest

from app.services.paddle_verification import PaddleVerificationClient, PaddleVerificationError


def fake_client(*, status="completed", price_id="pri_01m5dzkt763zextq3e4skat7ca", quantity=1):
    def respond(request):
        if request.url.path.startswith("/transactions/"):
            return httpx.Response(200, json={"data": {
                "id": "txn_test123", "status": status, "subscription_id": None,
                "customer_id": "ctm_test123", "items": [{
                    "quantity": quantity, "price": {"id": price_id, "billing_cycle": None}
                }],
            }})
        if request.url.path.startswith("/customers/"):
            return httpx.Response(200, json={"data": {
                "id": "ctm_test123", "email": "buyer@example.com"
            }})
        return httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(respond))


def verifier(settings, **kwargs):
    cfg = settings.model_copy(update={"paddle_api_key": "dummy-test-key"})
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
])
def test_reject_unapproved_purchases(settings, kwargs):
    with pytest.raises(PaddleVerificationError):
        verifier(settings, **kwargs).verify_main_purchase("txn_test123")


def test_cannot_verify_simulation_id(settings):
    with pytest.raises(PaddleVerificationError):
        verifier(settings).verify_main_purchase("ntfsimevt_123")


def test_requires_private_api_key(settings):
    with pytest.raises(PaddleVerificationError):
        PaddleVerificationClient(settings)
