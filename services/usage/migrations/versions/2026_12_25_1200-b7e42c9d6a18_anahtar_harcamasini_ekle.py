"""Kayda anahtarlara bölünen tutarı ve günlük anahtar özetini ekle

Revision ID: b7e42c9d6a18
Revises: 6d3f8a2b9e15
Create Date: 2026-12-25 12:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b7e42c9d6a18"
down_revision: str | Sequence[str] | None = "6d3f8a2b9e15"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Eski kayıtların hangi anahtarla gittiği bilinmiyor, listeleri boş kalır.
    op.add_column(
        "tbl_usage_records",
        sa.Column("key_costs", postgresql.JSONB(), server_default="[]", nullable=False),
    )
    op.create_table(
        "tbl_usage_daily_keys",
        sa.Column("usage_date", sa.Date(), nullable=False),
        sa.Column("key_id", sa.UUID(), nullable=False),
        sa.Column("total_cost", sa.BigInteger(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("total_cost >= 0", name=op.f("ck_tbl_usage_daily_keys_not_negative")),
        sa.PrimaryKeyConstraint("usage_date", "key_id", name=op.f("pk_tbl_usage_daily_keys")),
    )


def downgrade() -> None:
    op.drop_table("tbl_usage_daily_keys")
    op.drop_column("tbl_usage_records", "key_costs")
