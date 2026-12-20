"""tbl_spending_limits tablosunu ekle

Revision ID: 7d2f90b4e6a1
Revises: 4c8e17a9b2d6
Create Date: 2026-12-20 10:00:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7d2f90b4e6a1"
down_revision: str | Sequence[str] | None = "4c8e17a9b2d6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_spending_limits",
        sa.Column("id", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("total_limit_cost", sa.BigInteger(), nullable=False),
        sa.Column("free_limit_cost", sa.BigInteger(), nullable=False),
        sa.Column("free_workspace_limit_cost", sa.BigInteger(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("id", name=op.f("ck_tbl_spending_limits_single_row")),
        sa.CheckConstraint(
            "0 <= free_workspace_limit_cost AND free_workspace_limit_cost <= free_limit_cost"
            " AND free_limit_cost <= total_limit_cost",
            name=op.f("ck_tbl_spending_limits_order"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_spending_limits")),
    )
    # Genel 5 dolar, ücretsiz 2 dolar, çalışma alanı başına ücretsiz 0,10 dolar.
    op.execute(
        "INSERT INTO tbl_spending_limits"
        " (total_limit_cost, free_limit_cost, free_workspace_limit_cost)"
        " VALUES (500000000, 200000000, 10000000)"
    )


def downgrade() -> None:
    op.drop_table("tbl_spending_limits")
