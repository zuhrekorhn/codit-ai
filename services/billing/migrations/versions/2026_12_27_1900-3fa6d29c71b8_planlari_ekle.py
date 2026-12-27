"""Aylık planların tablosunu ve taslak planları ekle

Revision ID: 3fa6d29c71b8
Revises: c8d41f6a27be
Create Date: 2026-12-27 19:00:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY

revision: str = "3fa6d29c71b8"
down_revision: str | Sequence[str] | None = "c8d41f6a27be"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_plans",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("price_usd_cents", sa.BigInteger(), nullable=False),
        sa.Column("millicredits", sa.BigInteger(), nullable=False),
        sa.Column("features", ARRAY(sa.Text()), nullable=False),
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
            "price_usd_cents > 0 AND millicredits > 0", name=op.f("ck_tbl_plans_positive")
        ),
        sa.CheckConstraint(
            "features <@ ARRAY['image', 'video']", name=op.f("ck_tbl_plans_features")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_plans")),
        sa.UniqueConstraint("name", name=op.f("uq_tbl_plans_name")),
    )
    # Yol haritasındaki taslak. Satışta değiller, fiyatları panelden değişir.
    op.execute(
        "INSERT INTO tbl_plans (name, price_usd_cents, millicredits, features, is_active) VALUES"
        " ('Temel', 1000, 6000000, '{}', false), ('Pro', 2000, 13000000, '{image}', false)"
    )


def downgrade() -> None:
    op.drop_table("tbl_plans")
