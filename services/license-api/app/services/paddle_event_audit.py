"""Read-only identification of old Sandbox events missing transaction IDs.

Paddle events are retained for a limited period. This script never edits the
database, creates a license, or sends email.
Run: python -m app.services.paddle_event_audit
"""
from getpass import getpass

import httpx
from sqlalchemy import select
from sqlalchemy.engine import make_url

from app.config import get_settings
from app.db.session import SessionLocal
from app.models.webhook_event import WebhookEvent

BASE = "https://sandbox-api.paddle.com"
MAX_PAGES = 15


def check_settings(settings):
    if settings.environment != "development" or settings.paddle_sandbox is not True:
        raise ValueError("Sandbox development environment required")
    url = make_url(settings.database_url)
    if url.database != "kenjibalance_paddle_test" or not url.drivername.startswith("postgresql"):
        raise ValueError("Isolated Paddle test PostgreSQL database required")


def find_event_transactions(client: httpx.Client, token: str, event_ids: set[str]) -> dict[str, str]:
    """Find events by exact event ID using Paddle's read-only event stream."""
    if not event_ids:
        return {}
    url = BASE + "/events"
    params = {"event_type": "transaction.completed", "per_page": 200}
    matched: dict[str, str] = {}
    for _ in range(MAX_PAGES):
        response = client.get(
            url, params=params,
            headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        )
        response.raise_for_status()
        payload = response.json()
        events = payload.get("data")
        pagination = (payload.get("meta") or {}).get("pagination")
        if not isinstance(events, list) or not isinstance(pagination, dict):
            raise ValueError("Unexpected Paddle event response")
        for event in events:
            if not isinstance(event, dict) or event.get("event_id") not in event_ids:
                continue
            data = event.get("data")
            if event.get("event_type") != "transaction.completed" or not isinstance(data, dict):
                raise ValueError("Event payload did not match expected type")
            transaction_id = data.get("id")
            if not isinstance(transaction_id, str) or not transaction_id.startswith("txn_"):
                raise ValueError("Event has no valid Paddle transaction ID")
            matched[event["event_id"]] = transaction_id
        if len(matched) == len(event_ids) or pagination.get("has_more") is False:
            break
        next_url = pagination.get("next")
        if not isinstance(next_url, str) or not next_url.startswith(BASE + "/events?"):
            raise ValueError("Unexpected Paddle pagination URL")
        url, params = next_url, None
    return matched


def main():
    settings = get_settings()
    check_settings(settings)
    with SessionLocal() as db:
        rows = db.scalars(
            select(WebhookEvent).where(
                WebhookEvent.provider == "paddle",
                WebhookEvent.event_type == "transaction.completed",
                WebhookEvent.transaction_id.is_(None),
                WebhookEvent.dedupe_key.like("evt_%"),
            )
        ).all()
        ids = {row.dedupe_key for row in rows}
    print(f"Real Paddle event IDs awaiting identification: {len(ids)}")
    if not ids:
        print("Nothing to identify; database unchanged.")
        return
    token = getpass("Paddle Sandbox API key (not displayed): ").strip()
    if not token.startswith("pdl_sdbx_apikey_"):
        raise ValueError("Paddle Sandbox API key required")
    with httpx.Client(timeout=20.0) as client:
        matches = find_event_transactions(client, token, ids)
    for event_id in sorted(ids):
        print(f"{event_id} -> {matches.get(event_id, 'NOT FOUND in Paddle event history')}")
    print("READ ONLY: no database changes, no licenses generated, no emails sent.")


if __name__ == "__main__":
    main()
