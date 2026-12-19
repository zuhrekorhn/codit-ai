"""tbl_spendings tablosunu ekle

Revision ID: 64cbed80f3cd
Revises: f7085c6acdb7
Create Date: 2026-12-19 10:15:07.691326+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "64cbed80f3cd"
down_revision: str | Sequence[str] | None = "f7085c6acdb7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_spendings",
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("ref_id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=True),
        sa.Column("trial_session_id", sa.UUID(), nullable=True),
        sa.Column("kind", sa.Text(), nullable=True),
        sa.Column("max_duration_seconds", sa.Integer(), nullable=True),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("is_free", sa.Boolean(), nullable=False),
        sa.Column("estimated_cost", sa.BigInteger(), nullable=False),
        sa.Column("reported_cost", sa.BigInteger(), nullable=True),
        sa.Column("counted_cost", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(status = 'reported') = (reported_cost IS NOT NULL)",
            name=op.f("ck_tbl_spendings_reported_cost"),
        ),
        sa.CheckConstraint(
            "CASE source WHEN 'chat' THEN kind IS NULL"
            " ELSE kind IS NOT NULL OR status = 'cancelled' END",
            name=op.f("ck_tbl_spendings_kind_source"),
        ),
        sa.CheckConstraint("kind IN ('image', 'video')", name=op.f("ck_tbl_spendings_kind")),
        sa.CheckConstraint(
            "num_nonnulls(workspace_id, trial_session_id) = 1"
            " OR (status = 'cancelled' AND num_nonnulls(workspace_id, trial_session_id) = 0)",
            name=op.f("ck_tbl_spendings_owner"),
        ),
        sa.CheckConstraint("source IN ('chat', 'media')", name=op.f("ck_tbl_spendings_source")),
        sa.CheckConstraint(
            "status IN ('open', 'reported', 'cancelled')", name=op.f("ck_tbl_spendings_status")
        ),
        sa.CheckConstraint(
            "estimated_cost >= 0 AND reported_cost >= 0 AND counted_cost >= 0",
            name=op.f("ck_tbl_spendings_not_negative"),
        ),
        sa.PrimaryKeyConstraint("source", "ref_id", name=op.f("pk_tbl_spendings")),
    )
    op.create_index(
        op.f("ix_tbl_spendings_created_at"), "tbl_spendings", ["created_at"], unique=False
    )
    op.create_index(
        "ix_tbl_spendings_workspace_id_day_free",
        "tbl_spendings",
        ["workspace_id", "day"],
        unique=False,
        postgresql_where=sa.text("is_free"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_tbl_spendings_workspace_id_day_free",
        table_name="tbl_spendings",
        postgresql_where=sa.text("is_free"),
    )
    op.drop_index(op.f("ix_tbl_spendings_created_at"), table_name="tbl_spendings")
    op.drop_table("tbl_spendings")
