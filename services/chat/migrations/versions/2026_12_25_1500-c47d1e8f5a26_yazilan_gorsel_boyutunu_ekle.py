"""Kullanıcının yazdığı görsel boyutunu ekle

Revision ID: c47d1e8f5a26
Revises: a92e6d4b7f13
Create Date: 2026-12-25 15:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c47d1e8f5a26"
down_revision: str | Sequence[str] | None = "a92e6d4b7f13"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "tbl_messages"
CHECKS = {
    "image_size": "(image_width IS NULL) = (image_height IS NULL)",
    "image_size_positive": "image_width > 0 AND image_height > 0",
    "image_size_options": "image_width IS NULL OR image_aspect IS NOT NULL",
}


def upgrade() -> None:
    # Var olan görsellerde boyut yazılıp yazılmadığı bilinmiyor, boş kalır.
    op.add_column(TABLE, sa.Column("image_width", sa.Integer(), nullable=True))
    op.add_column(TABLE, sa.Column("image_height", sa.Integer(), nullable=True))
    for name, condition in CHECKS.items():
        op.create_check_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, condition)


def downgrade() -> None:
    for name in CHECKS:
        op.drop_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, type_="check")
    op.drop_column(TABLE, "image_height")
    op.drop_column(TABLE, "image_width")
