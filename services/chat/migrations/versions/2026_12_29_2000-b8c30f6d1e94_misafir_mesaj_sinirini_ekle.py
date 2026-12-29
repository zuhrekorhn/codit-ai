"""Misafirin mesaj uzunluğu sınırını tutan tabloyu ekle

Revision ID: b8c30f6d1e94
Revises: f4c61b9e2d08
Create Date: 2026-12-29 20:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b8c30f6d1e94"
down_revision: str | Sequence[str] | None = "f4c61b9e2d08"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_guest_settings",
        sa.Column("id", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("max_characters", sa.Integer(), nullable=False),
        sa.CheckConstraint("id", name=op.f("ck_tbl_guest_settings_single_row")),
        sa.CheckConstraint(
            "max_characters BETWEEN 500 AND 10000",
            name=op.f("ck_tbl_guest_settings_max_characters"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_guest_settings")),
    )
    op.execute("INSERT INTO tbl_guest_settings (max_characters) VALUES (4000)")


def downgrade() -> None:
    op.drop_table("tbl_guest_settings")
