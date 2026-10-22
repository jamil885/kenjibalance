"""Store secure license delivery state.

Revision ID: 0004_license_deliveries
Revises: 0003_paddle_transaction_queue
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_license_deliveries"
down_revision: str | None = "0003_paddle_transaction_queue"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "license_deliveries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("license_id", sa.Uuid(), sa.ForeignKey("licenses.id"), nullable=False),
        sa.Column("recipient_hash", sa.LargeBinary(32), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("provider_message_id", sa.String(128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("license_id", name="uq_license_deliveries_license_id"),
    )


def downgrade() -> None:
    op.drop_table("license_deliveries")
