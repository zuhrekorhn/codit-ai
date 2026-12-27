"""Şikâyet tablosunu ekle

Revision ID: d7f2a81c6e35
Revises: e15b7c93d0a4
Create Date: 2026-12-27 07:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d7f2a81c6e35"
down_revision: str | Sequence[str] | None = "e15b7c93d0a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_message_reports",
        sa.Column("message_id", sa.UUID(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("note_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("note_key_id", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "reason IN ('inaccurate', 'harmful', 'offensive', 'illegal', 'refused', 'other')",
            name=op.f("ck_tbl_message_reports_reason"),
        ),
        sa.CheckConstraint(
            "(note_encrypted IS NULL) = (note_key_id IS NULL)",
            name=op.f("ck_tbl_message_reports_note"),
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["tbl_messages.id"],
            name=op.f("fk_tbl_message_reports_message_id_tbl_messages"),
        ),
        sa.ForeignKeyConstraint(
            ["note_key_id"],
            ["tbl_data_keys.id"],
            name=op.f("fk_tbl_message_reports_note_key_id_tbl_data_keys"),
        ),
        sa.PrimaryKeyConstraint("message_id", name=op.f("pk_tbl_message_reports")),
    )


def downgrade() -> None:
    op.drop_table("tbl_message_reports")
