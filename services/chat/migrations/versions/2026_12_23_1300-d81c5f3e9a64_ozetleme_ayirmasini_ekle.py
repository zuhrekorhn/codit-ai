"""Sohbete özetleme ayırmasını ekle

Revision ID: d81c5f3e9a64
Revises: b6e4d29a7c13
Create Date: 2026-12-23 13:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d81c5f3e9a64"
down_revision: str | Sequence[str] | None = "b6e4d29a7c13"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tbl_conversations",
        sa.Column("summary_started_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("tbl_conversations", "summary_started_at")
