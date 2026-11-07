"""track provider order for refund enforcement

Revision ID: 0002_license_refunds
Revises: 0001_license_foundation
Create Date: 2026-10-09
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0002_license_refunds"
down_revision: str | None = "0001_license_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "licenses",
        sa.Column("provider_order_id", sa.String(length=128), nullable=True),
    )
    op.create_unique_constraint(
        "uq_licenses_provider_order_id",
        "licenses",
        ["provider_order_id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_licenses_provider_order_id",
        "licenses",
        type_="unique",
    )
    op.drop_column("licenses", "provider_order_id")
