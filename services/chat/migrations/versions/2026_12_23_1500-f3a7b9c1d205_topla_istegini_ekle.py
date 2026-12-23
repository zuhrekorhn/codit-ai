"""Sohbete "Topla" isteğini ekle

Revision ID: f3a7b9c1d205
Revises: d81c5f3e9a64
Create Date: 2026-12-23 15:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f3a7b9c1d205"
down_revision: str | Sequence[str] | None = "d81c5f3e9a64"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tbl_conversations",
        sa.Column("summary_use_now", sa.Boolean(), server_default=sa.false(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("tbl_conversations", "summary_use_now")
