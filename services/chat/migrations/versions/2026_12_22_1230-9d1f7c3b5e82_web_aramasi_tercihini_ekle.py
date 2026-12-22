"""Sohbete web araması tercihini ekle

Revision ID: 9d1f7c3b5e82
Revises: 3e8b6d2a9c41
Create Date: 2026-12-22 12:30:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9d1f7c3b5e82"
down_revision: str | Sequence[str] | None = "3e8b6d2a9c41"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Arama varsayılan olarak açıktır, eski sohbetler de öyle başlar (ADR 0017).
    op.add_column(
        "tbl_conversations",
        sa.Column("web_search", sa.Boolean(), server_default=sa.true(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("tbl_conversations", "web_search")
