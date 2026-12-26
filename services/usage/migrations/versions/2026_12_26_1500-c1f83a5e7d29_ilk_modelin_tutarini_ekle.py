"""Kayda yedeğe geçmeden önceki modelin tutarını ekle

Revision ID: c1f83a5e7d29
Revises: b7e42c9d6a18
Create Date: 2026-12-26 15:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c1f83a5e7d29"
down_revision: str | Sequence[str] | None = "b7e42c9d6a18"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Eski kayıtlarda iki modelin tutarı ayrılamıyor, 0 kalır.
    op.add_column(
        "tbl_usage_records",
        sa.Column("fallback_from_cost", sa.BigInteger(), server_default="0", nullable=False),
    )
    op.create_check_constraint(
        op.f("ck_tbl_usage_records_fallback_from_cost"),
        "tbl_usage_records",
        "fallback_from_cost = 0 OR (fallback_from_cost BETWEEN 1 AND platform_cost"
        " AND fallback_from_model_id IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_tbl_usage_records_fallback_from_cost"), "tbl_usage_records", type_="check"
    )
    op.drop_column("tbl_usage_records", "fallback_from_cost")
