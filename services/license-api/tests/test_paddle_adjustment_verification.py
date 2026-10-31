"""Paddle adjustment checks use mocked API responses, never payments."""
import httpx
import pytest

from app.services.paddle_verification import PaddleVerificationClient, PaddleVerificationError


@pytest.mark.parametrize("action,status,kind,allowed", [
    ("refund", "approved", "full", True),
    ("chargeback", "approved", "full", True),
    ("chargeback_warning", "approved", "full", False),
    ("chargeback_warning", "pending_approval", "full", False),
    ("chargeback_reverse", "approved", "full", False),
    ("refund", "pending_approval", "full", False),
    ("refund", "approved", "partial", False),
    ("refund", "rejected", "full", False),
    ("credit", "approved", "full", False),
])
def test_adjustment_verification_requires_full_adverse(settings, action, status, kind, allowed):
    def reply(request):
        assert request.url.path == "/adjustments"
        assert request.url.params.get("transaction_id") == "txn_verified_refund"
        return httpx.Response(200, json={
            "data": [{
                "id": "adj_verified_refund",
                "transaction_id": "txn_verified_refund",
                "action": action,
                "status": status,
                "type": kind,
            }],
            "meta": {"pagination": {"has_more": False}},
        })
    cfg = settings.model_copy(update={
        "paddle_sandbox": True,
        "paddle_api_key": "pdl_sdbx_apikey_test",
    })
    verifier = PaddleVerificationClient(cfg, httpx.Client(transport=httpx.MockTransport(reply)))
    if allowed:
        assert verifier.verify_full_adverse_adjustment("txn_verified_refund") is None
    else:
        with pytest.raises(PaddleVerificationError):
            verifier.verify_full_adverse_adjustment("txn_verified_refund")
