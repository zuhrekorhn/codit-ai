"""Saatlik yükleme sınırını ve admin denetim kaydını ekle

Revision ID: e6a92d47c3f8
Revises: d83b5f0a7c26
Create Date: 2026-12-29 22:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from codit_platform.audit import create_audit_logs_table, drop_audit_logs_table

revision: str = "e6a92d47c3f8"
down_revision: str | Sequence[str] | None = "d83b5f0a7c26"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_upload_settings",
        sa.Column("id", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("images_per_hour", sa.Integer(), nullable=False),
        sa.CheckConstraint("id", name=op.f("ck_tbl_upload_settings_single_row")),
        sa.CheckConstraint(
            "images_per_hour BETWEEN 5 AND 300",
            name=op.f("ck_tbl_upload_settings_images_per_hour"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_upload_settings")),
    )
    op.execute("INSERT INTO tbl_upload_settings (images_per_hour) VALUES (60)")
    create_audit_logs_table()


def downgrade() -> None:
    drop_audit_logs_table()
    op.drop_table("tbl_upload_settings")
