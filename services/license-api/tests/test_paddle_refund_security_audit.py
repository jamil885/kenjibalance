"""Refund safety regression audit: no real Paddle calls or money movement."""
import httpx
import pytest

from app.services.paddle_verification import (
    PaddleAdjustmentReviewRequired, PaddleVerificationClient,
    PaddleVerificationError,
)


def verified_client(settings, adjustments):
    def handle(request):
        assert request.url.path == "/adjustments"
        assert request.url.params.get("transaction_id") == "txn_audited"
        return httpx.Response(200, json={
            "data": adjustments,
            "meta": {"pagination": {"has_more": False}},
        })
    cfg = settings.model_copy(update={
        "paddle_api_key": "pdl_sdbx_apikey_audit_only",
        "paddle_sandbox": True,
    })
    return PaddleVerificationClient(cfg, httpx.Client(
        transport=httpx.MockTransport(handle),
    ))


def adjustment(*, action="refund", status="approved", kind="full", txn="txn_audited"):
    return {
        "id": "adj_security_audit",
        "transaction_id": txn,
        "action": action,
        "status": status,
        "type": kind,
    }


def test_warning_cannot_revoke_even_if_mislabeled_approved(settings):
    verifier = verified_client(settings, [adjustment(action="chargeback_warning")])
    with pytest.raises(PaddleAdjustmentReviewRequired):
        verifier.verify_full_adverse_adjustment("txn_audited")


def test_full_refund_and_unresolved_warning_require_review(settings):
    verifier = verified_client(settings, [
        adjustment(action="refund"),
        adjustment(action="chargeback_warning", status="pending_approval"),
    ])
    with pytest.raises(PaddleAdjustmentReviewRequired):
        verifier.verify_full_adverse_adjustment("txn_audited")


def test_other_transaction_adjustment_cannot_authorize_revocation(settings):
    verifier = verified_client(settings, [adjustment(txn="txn_other")])
    with pytest.raises(PaddleVerificationError, match="unexpected Paddle adjustment"):
        verifier.verify_full_adverse_adjustment("txn_audited")


def test_empty_adjustments_do_not_authorize_revocation(settings):
    verifier = verified_client(settings, [])
    with pytest.raises(PaddleAdjustmentReviewRequired):
        verifier.verify_full_adverse_adjustment("txn_audited")


def test_paddle_api_failure_does_not_authorize_revocation(settings):
    def unavailable(request):
        return httpx.Response(503)
    cfg = settings.model_copy(update={
        "paddle_api_key": "pdl_sdbx_apikey_audit_only",
        "paddle_sandbox": True,
    })
    verifier = PaddleVerificationClient(cfg, httpx.Client(
        transport=httpx.MockTransport(unavailable),
    ))
    with pytest.raises(PaddleVerificationError, match="could not verify Paddle adjustments"):
        verifier.verify_full_adverse_adjustment("txn_audited")
