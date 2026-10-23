"""Read-only preview of eligible Paddle Sandbox license emails.

Does not call Paddle API or Nitrosend and never sends mail.
Run from services/license-api:
    python -m app.services.paddle_dispatch_preview
"""
from app.config import get_settings
from app.db.session import SessionLocal
from app.services.paddle_dispatch import prepared_transaction_ids
from app.services.paddle_event_cli import check_sandbox_settings


def main() -> None:
    settings = get_settings()
    check_sandbox_settings(settings)
    with SessionLocal() as db:
        transactions = prepared_transaction_ids(db, settings)
    print(f"Eligible prepared license deliveries: {len(transactions)}")
    for transaction_id in transactions:
        print(f"PREPARED transaction: {transaction_id}")
    print("PREVIEW ONLY: no changes to database, no license keys accessed, no emails sent.")


if __name__ == "__main__":
    main()
