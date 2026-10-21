"""Store Paddle transaction ID for durable fulfillment queue.

Revision ID: 0003_paddle_transaction_queue
Revises: 0002_license_refunds
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_paddle_transaction_queue"
down_revision: str | None = "0002_license_refunds"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("webhook_events", sa.Column("transaction_id", sa.String(128), nullable=True))


def downgrade() -> None:
    op.drop_column("webhook_events", "transaction_id")
