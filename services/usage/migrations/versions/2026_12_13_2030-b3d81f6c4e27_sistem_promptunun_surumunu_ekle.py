"""Kullanım kaydına sistem promptunun sürümünü ekle

Revision ID: b3d81f6c4e27
Revises: 9a6655f991a7
Create Date: 2026-12-13 20:30:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b3d81f6c4e27"
down_revision: str | Sequence[str] | None = "9a6655f991a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Eski kayıtlarda boş kalır. O cevaplar sistem promptu olmadan üretildi.
    op.add_column("tbl_usage_records", sa.Column("system_prompt_version", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("tbl_usage_records", "system_prompt_version")
