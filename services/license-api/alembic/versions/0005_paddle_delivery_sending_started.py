"""Track Paddle email sending start and quarantine legacy in-flight rows.

Revision ID: 0005_paddle_delivery_sending_started
Revises: 0004_license_deliveries
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_paddle_delivery_sending_started"
down_revision: str | None = "0004_license_deliveries"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "license_deliveries",
        sa.Column("sending_started_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Existing SENDING rows predate the timestamp and cannot be proven safe
    # to retry. Quarantine them for manual review during the migration.
    op.execute(
        "UPDATE license_deliveries "
        "SET status = 'REVIEW_REQUIRED' "
        "WHERE status = 'SENDING'"
    )


def downgrade() -> None:
    op.drop_column("license_deliveries", "sending_started_at")
