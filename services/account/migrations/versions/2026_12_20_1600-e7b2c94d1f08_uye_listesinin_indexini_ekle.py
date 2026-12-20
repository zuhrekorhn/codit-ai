"""Üye listesinin index'ini ekle

Revision ID: e7b2c94d1f08
Revises: d4e7a1b93c52
Create Date: 2026-12-20 16:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "e7b2c94d1f08"
down_revision: str | Sequence[str] | None = "d4e7a1b93c52"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index("ix_tbl_users_created_at_id", "tbl_users", ["created_at", "id"])


def downgrade() -> None:
    op.drop_index("ix_tbl_users_created_at_id", table_name="tbl_users")
