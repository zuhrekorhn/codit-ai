"""tbl_media_jobs'a key_id sütununu ekle

Revision ID: d83b5f0a7c26
Revises: c4f1a7e2b958
Create Date: 2026-12-25 12:00:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d83b5f0a7c26"
down_revision: str | Sequence[str] | None = "c4f1a7e2b958"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Eski işlerde anahtar bilinmiyor, sütun boş kalır.
    op.add_column("tbl_media_jobs", sa.Column("key_id", sa.UUID(), nullable=True))


def downgrade() -> None:
    op.drop_column("tbl_media_jobs", "key_id")
