import httpx
import pytest

from app.services.paddle_event_audit import check_settings, find_event_transactions


def test_event_audit_matches_exact_event_ids():
    def handler(request):
        assert request.url.path == "/events"
        return httpx.Response(200, json={
            "data": [
                {"event_id": "evt_main", "event_type": "transaction.completed", "data": {"id": "txn_main"}},
                {"event_id": "evt_extra", "event_type": "transaction.completed", "data": {"id": "txn_extra"}},
            ],
            "meta": {"pagination": {"has_more": False}},
        })
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        matched = find_event_transactions(client, "fake", {"evt_main"})
    assert matched == {"evt_main": "txn_main"}


def test_audit_does_not_accept_bad_transaction_id():
    def handler(request):
        return httpx.Response(200, json={
            "data": [{"event_id": "evt_bad", "event_type": "transaction.completed", "data": {"id": "bad"}}],
            "meta": {"pagination": {"has_more": False}},
        })
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError, match="transaction ID"):
            find_event_transactions(client, "fake", {"evt_bad"})


def test_audit_requires_isolated_sandbox(settings):
    with pytest.raises(ValueError):
        check_settings(settings)
    cfg = settings.model_copy(update={
        "environment": "development", "paddle_sandbox": True,
        "database_url": "postgresql+psycopg://localhost/kenjibalance_paddle_test",
    })
    check_settings(cfg)
