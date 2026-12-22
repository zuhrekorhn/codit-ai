"""Sistem promptunun görsel bölümünü ekle

Revision ID: b8e4d1f36c72
Revises: a6d2f4c81e57
Create Date: 2026-12-22 20:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b8e4d1f36c72"
down_revision: str | Sequence[str] | None = "a6d2f4c81e57"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Eski sürümlerde boş kalır, yani onlar yayındayken yazıyla görsel istenemez.
    op.add_column("tbl_system_prompts", sa.Column("image_text", sa.Text()))


def downgrade() -> None:
    op.drop_column("tbl_system_prompts", "image_text")
