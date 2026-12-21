"""tbl_media_jobs'a finished_at index'ini ekle

Revision ID: 4f660eb24c04
Revises: 5dec6ad39b25
Create Date: 2026-12-21 05:00:00.000000+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "4f660eb24c04"
down_revision: str | Sequence[str] | None = "5dec6ad39b25"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Worker son bir saatte kapanan işleri 30 saniyede bir sayar. Tablo silinmediği için index'siz
    # sayım zamanla bütün tabloyu tarardı. Tablo bugün küçük, CONCURRENTLY gerekmiyor.
    op.create_index(op.f("ix_tbl_media_jobs_finished_at"), "tbl_media_jobs", ["finished_at"])


def downgrade() -> None:
    op.drop_index(op.f("ix_tbl_media_jobs_finished_at"), table_name="tbl_media_jobs")
