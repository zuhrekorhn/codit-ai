"""Ek kredi paketlerinin tablosunu ve taslak paketi ekle

Revision ID: 91be47d0e3a5
Revises: 3fa6d29c71b8
Create Date: 2026-12-27 20:00:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "91be47d0e3a5"
down_revision: str | Sequence[str] | None = "3fa6d29c71b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_credit_packs",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("price_usd_cents", sa.BigInteger(), nullable=False),
        sa.Column("millicredits", sa.BigInteger(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "price_usd_cents > 0 AND millicredits > 0", name=op.f("ck_tbl_credit_packs_positive")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_credit_packs")),
        sa.UniqueConstraint("name", name=op.f("uq_tbl_credit_packs_name")),
    )
    # Yol haritasındaki taslak. Satışta değil, fiyatı panelden değişir.
    op.execute(
        "INSERT INTO tbl_credit_packs (name, price_usd_cents, millicredits, is_active) VALUES"
        " ('Ek paket', 1000, 6000000, false)"
    )


def downgrade() -> None:
    op.drop_table("tbl_credit_packs")
