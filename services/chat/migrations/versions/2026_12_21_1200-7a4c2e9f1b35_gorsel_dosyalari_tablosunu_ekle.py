"""Görsel dosyaları tablosunu ekle

Revision ID: 7a4c2e9f1b35
Revises: c83e5a1f7d20
Create Date: 2026-12-21 12:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7a4c2e9f1b35"
down_revision: str | Sequence[str] | None = "c83e5a1f7d20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_message_media_files",
        sa.Column("message_id", sa.UUID(), nullable=False),
        sa.Column("file_id", sa.UUID(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("position >= 0", name=op.f("ck_tbl_message_media_files_position")),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["tbl_messages.id"],
            name=op.f("fk_tbl_message_media_files_message_id_tbl_messages"),
        ),
        sa.PrimaryKeyConstraint("message_id", "file_id", name=op.f("pk_tbl_message_media_files")),
        sa.UniqueConstraint(
            "message_id", "position", name=op.f("uq_tbl_message_media_files_message_id_position")
        ),
    )


def downgrade() -> None:
    op.drop_table("tbl_message_media_files")
