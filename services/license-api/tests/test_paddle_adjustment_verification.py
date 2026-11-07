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
        if request.url.path == "/transactions/txn_verified_refund":
            return httpx.Response(200, json={
                "data": {
                    "id": "txn_verified_refund",
                    "status": "completed",
                    "currency_code": "USD",
                    "details": {
                        "line_items": [],
                        "totals": {"grand_total": "15000"},
                    },
                },
            })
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



@pytest.mark.parametrize(
    "mutation,allowed",
    [
        ("valid", True),
        ("full_item_null_amount", True),
        ("partial_item", False),
        ("amount_mismatch", False),
        ("missing_item", False),
        ("duplicate_item", False),
        ("transaction_total_mismatch", False),
        ("adjustment_total_mismatch", False),
        ("multiple_adjustments", False),
    ],
)
def test_partial_adjustment_requires_complete_unique_item_coverage(
    settings, mutation, allowed,
):
    original_item = {
        "id": "txnitm_original",
        "totals": {"total": "15000"},
    }
    adjusted_item = {
        "item_id": "txnitm_original",
        "type": "full",
        "amount": "15000",
        "totals": {"total": "15000"},
    }
    transaction_total = "15000"
    adjustment_total = "15000"
    adjustment_items = [adjusted_item]
    adjustments = [{
        "id": "adj_verified_refund",
        "transaction_id": "txn_verified_refund",
        "action": "refund",
        "status": "approved",
        "type": "partial",
        "totals": {"currency_code": "USD", "total": adjustment_total},
        "items": adjustment_items,
    }]

    if mutation == "full_item_null_amount":
        adjusted_item["amount"] = None
    elif mutation == "partial_item":
        adjusted_item["type"] = "partial"
    elif mutation == "amount_mismatch":
        adjusted_item["amount"] = "14999"
        adjusted_item["totals"]["total"] = "14999"
    elif mutation == "missing_item":
        adjustment_items = []
        adjustments[0]["items"] = adjustment_items
    elif mutation == "duplicate_item":
        adjustment_items.append(dict(adjusted_item))
    elif mutation == "transaction_total_mismatch":
        transaction_total = "15001"
    elif mutation == "adjustment_total_mismatch":
        adjustment_total = "14999"
        adjustments[0]["totals"]["total"] = adjustment_total
    elif mutation == "multiple_adjustments":
        adjustments.append({
            **adjustments[0],
            "id": "adj_second_refund",
        })

    def reply(request):
        if request.url.path == "/adjustments":
            return httpx.Response(200, json={
                "data": adjustments,
                "meta": {"pagination": {"has_more": False}},
            })
        assert request.url.path == "/transactions/txn_verified_refund"
        return httpx.Response(200, json={
            "data": {
                "id": "txn_verified_refund",
                "status": "completed",
                "currency_code": "USD",
                "details": {
                    "line_items": [original_item],
                    "totals": {"grand_total": transaction_total},
                },
            },
        })

    cfg = settings.model_copy(update={
        "paddle_sandbox": True,
        "paddle_api_key": "pdl_sdbx_apikey_test",
    })
    verifier = PaddleVerificationClient(
        cfg, httpx.Client(transport=httpx.MockTransport(reply)),
    )
    if allowed:
        assert verifier.verify_full_adverse_adjustment("txn_verified_refund") is None
    else:
        with pytest.raises(PaddleVerificationError):
            verifier.verify_full_adverse_adjustment("txn_verified_refund")
