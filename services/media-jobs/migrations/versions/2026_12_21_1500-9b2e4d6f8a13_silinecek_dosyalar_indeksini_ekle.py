"""tbl_media_files'a silinecek dosyaların index'ini ekle

Revision ID: 9b2e4d6f8a13
Revises: 4f660eb24c04
Create Date: 2026-12-21 15:00:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9b2e4d6f8a13"
down_revision: str | Sequence[str] | None = "4f660eb24c04"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEX = "ix_tbl_media_files_deleted_at_marked"


def upgrade() -> None:
    # Silme döngüsü işaretli dosyaları 10 dakikada bir arar. İşaretli satır az olduğu için index
    # kısmi. Tablo bugün küçük, CONCURRENTLY gerekmiyor.
    op.create_index(
        INDEX,
        "tbl_media_files",
        ["deleted_at"],
        postgresql_where=sa.text("deleted_at IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index(INDEX, table_name="tbl_media_files")
