"""Görsel ayarlarını ekle

Revision ID: 3e8b6d2a9c41
Revises: 7a4c2e9f1b35
Create Date: 2026-12-21 18:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3e8b6d2a9c41"
down_revision: str | Sequence[str] | None = "7a4c2e9f1b35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHECKS = {
    "image_aspect": "image_aspect IN ('square', 'landscape', 'portrait')",
    "image_quality": "image_quality IN ('low', 'medium')",
    "image_options": "(image_aspect IS NULL) = (image_quality IS NULL)",
    "image_answer": "role <> 'assistant' OR (media_job_id IS NULL) = (image_aspect IS NULL)",
}


def upgrade() -> None:
    # Boş sütun eklemek tabloyu yeniden yazmaz. Bugün görsel cevabı olmadığı için kurallar
    # var olan satırların hepsini geçer.
    op.add_column("tbl_messages", sa.Column("image_aspect", sa.Text(), nullable=True))
    op.add_column("tbl_messages", sa.Column("image_quality", sa.Text(), nullable=True))
    for name, condition in CHECKS.items():
        op.create_check_constraint(op.f(f"ck_tbl_messages_{name}"), "tbl_messages", condition)


def downgrade() -> None:
    for name in CHECKS:
        op.drop_constraint(op.f(f"ck_tbl_messages_{name}"), "tbl_messages", type_="check")
    op.drop_column("tbl_messages", "image_quality")
    op.drop_column("tbl_messages", "image_aspect")
