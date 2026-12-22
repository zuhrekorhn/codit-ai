"""Sistem promptunun arama bölümünü ekle

Revision ID: 1f8c6e3b2a97
Revises: e52b7c90a4d1
Create Date: 2026-12-22 11:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "1f8c6e3b2a97"
down_revision: str | Sequence[str] | None = "e52b7c90a4d1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Eski sürümlerde boş kalır, yani onlar yayındayken arama yapılmaz.
    op.add_column("tbl_system_prompts", sa.Column("search_text", sa.Text()))


def downgrade() -> None:
    op.drop_column("tbl_system_prompts", "search_text")
