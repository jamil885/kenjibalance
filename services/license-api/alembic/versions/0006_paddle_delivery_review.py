"""Audit manual confirmation of ambiguous Paddle license deliveries.

Revision ID: 0006_paddle_delivery_review
Revises: 0005_paddle_delivery_started
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_paddle_delivery_review"
down_revision: str | None = "0005_paddle_delivery_started"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("license_deliveries", sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("license_deliveries", sa.Column("reviewed_by", sa.String(length=128), nullable=True))
    op.add_column("license_deliveries", sa.Column("review_reference", sa.String(length=256), nullable=True))
    op.add_column("license_deliveries", sa.Column("review_outcome", sa.String(length=32), nullable=True))


def downgrade() -> None:
    op.drop_column("license_deliveries", "review_outcome")
    op.drop_column("license_deliveries", "review_reference")
    op.drop_column("license_deliveries", "reviewed_by")
    op.drop_column("license_deliveries", "reviewed_at")
