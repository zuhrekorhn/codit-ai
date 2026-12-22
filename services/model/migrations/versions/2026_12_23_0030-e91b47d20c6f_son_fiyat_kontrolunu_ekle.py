"""Son fiyat kontrolünün zamanını tutan tabloyu ekle (ADR 0019)

Revision ID: e91b47d20c6f
Revises: c5f80a3e9d17
Create Date: 2026-12-23 00:30:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e91b47d20c6f"
down_revision: str | Sequence[str] | None = "c5f80a3e9d17"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_model_price_checks",
        sa.Column("id", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("checked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("unlisted_model_ids", sa.ARRAY(sa.UUID()), nullable=False),
        sa.CheckConstraint("id = 1", name=op.f("ck_tbl_model_price_checks_single_row")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_model_price_checks")),
    )


def downgrade() -> None:
    op.drop_table("tbl_model_price_checks")
