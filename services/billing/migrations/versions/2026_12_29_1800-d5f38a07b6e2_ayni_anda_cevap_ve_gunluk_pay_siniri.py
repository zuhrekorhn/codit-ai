"""Çalışma alanının aynı anda cevap ve günlük pay sınırlarını ekle

Revision ID: d5f38a07b6e2
Revises: 91be47d0e3a5
Create Date: 2026-12-29 18:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d5f38a07b6e2"
down_revision: str | Sequence[str] | None = "91be47d0e3a5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # server_default kalıyor: güncelleme sırasında çalışan eski kod bu sütunları bilmez.
    op.add_column(
        "tbl_spending_limits",
        sa.Column("max_open_answers", sa.Integer(), server_default=sa.text("3"), nullable=False),
    )
    op.add_column(
        "tbl_spending_limits",
        sa.Column(
            "workspace_share_percent", sa.Integer(), server_default=sa.text("100"), nullable=False
        ),
    )
    op.create_check_constraint(
        op.f("ck_tbl_spending_limits_max_open_answers"),
        "tbl_spending_limits",
        "max_open_answers BETWEEN 1 AND 20",
    )
    op.create_check_constraint(
        op.f("ck_tbl_spending_limits_workspace_share_percent"),
        "tbl_spending_limits",
        "workspace_share_percent BETWEEN 10 AND 100",
    )
    # Pay ücretli işleri de sayar, eski indeks yalnızca ücretsizleri tutuyordu.
    op.create_index("ix_tbl_spendings_workspace_id_day", "tbl_spendings", ["workspace_id", "day"])
    op.drop_index("ix_tbl_spendings_workspace_id_day_free", table_name="tbl_spendings")


def downgrade() -> None:
    op.create_index(
        "ix_tbl_spendings_workspace_id_day_free",
        "tbl_spendings",
        ["workspace_id", "day"],
        postgresql_where=sa.text("is_free"),
    )
    op.drop_index("ix_tbl_spendings_workspace_id_day", table_name="tbl_spendings")
    op.drop_constraint(
        op.f("ck_tbl_spending_limits_workspace_share_percent"), "tbl_spending_limits"
    )
    op.drop_constraint(op.f("ck_tbl_spending_limits_max_open_answers"), "tbl_spending_limits")
    op.drop_column("tbl_spending_limits", "workspace_share_percent")
    op.drop_column("tbl_spending_limits", "max_open_answers")
