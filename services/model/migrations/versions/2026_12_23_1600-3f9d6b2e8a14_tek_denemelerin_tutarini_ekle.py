"""Panelden yapılan tek denemelerin tutarını tutan tabloyu ekle

Revision ID: 3f9d6b2e8a14
Revises: e91b47d20c6f
Create Date: 2026-12-23 16:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3f9d6b2e8a14"
down_revision: str | Sequence[str] | None = "e91b47d20c6f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_model_tries",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("cost", sa.BigInteger(), nullable=False),
        sa.Column(
            "tried_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("cost > 0", name=op.f("ck_tbl_model_tries_cost")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_model_tries")),
    )
    op.create_index(op.f("ix_tbl_model_tries_tried_at"), "tbl_model_tries", ["tried_at"])


def downgrade() -> None:
    op.drop_table("tbl_model_tries")
