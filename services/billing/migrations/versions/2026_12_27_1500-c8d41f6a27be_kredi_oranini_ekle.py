"""1 doların ekranda kaç kredi olarak göründüğünü tutan tabloyu ekle

Revision ID: c8d41f6a27be
Revises: e2b7c40d91fa
Create Date: 2026-12-27 15:00:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c8d41f6a27be"
down_revision: str | Sequence[str] | None = "e2b7c40d91fa"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_credit_rate",
        sa.Column("id", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("credits_per_usd", sa.Integer(), nullable=False),
        sa.CheckConstraint("id", name=op.f("ck_tbl_credit_rate_single_row")),
        sa.CheckConstraint(
            "credits_per_usd > 0 AND 1000000 % credits_per_usd = 0",
            name=op.f("ck_tbl_credit_rate_credits_per_usd"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_credit_rate")),
    )
    # Bugüne kadarki oran: 1 dolar 1.000 kredi.
    op.execute("INSERT INTO tbl_credit_rate (credits_per_usd) VALUES (1000)")


def downgrade() -> None:
    op.drop_table("tbl_credit_rate")
