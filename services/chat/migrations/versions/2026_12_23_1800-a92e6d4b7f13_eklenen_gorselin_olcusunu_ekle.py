"""Eklenen görselin ölçüsünü ekle

Revision ID: a92e6d4b7f13
Revises: f3a7b9c1d205
Create Date: 2026-12-23 18:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a92e6d4b7f13"
down_revision: str | Sequence[str] | None = "f3a7b9c1d205"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "tbl_message_media_files"
CHECKS = {
    "size": "(width IS NULL) = (height IS NULL)",
    "size_positive": "width > 0 AND height > 0",
}


def upgrade() -> None:
    # Var olan satırlar üretilen görsellerindir, ölçüleri boş kalır.
    op.add_column(TABLE, sa.Column("width", sa.Integer(), nullable=True))
    op.add_column(TABLE, sa.Column("height", sa.Integer(), nullable=True))
    for name, condition in CHECKS.items():
        op.create_check_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, condition)


def downgrade() -> None:
    for name in CHECKS:
        op.drop_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, type_="check")
    op.drop_column(TABLE, "height")
    op.drop_column(TABLE, "width")
