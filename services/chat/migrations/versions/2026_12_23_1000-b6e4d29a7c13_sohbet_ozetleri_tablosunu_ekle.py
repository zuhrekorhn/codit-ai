"""Sohbet özetleri tablosunu ekle

Revision ID: b6e4d29a7c13
Revises: 9d1f7c3b5e82
Create Date: 2026-12-23 10:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b6e4d29a7c13"
down_revision: str | Sequence[str] | None = "9d1f7c3b5e82"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_conversation_summaries",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("conversation_id", sa.UUID(), nullable=False),
        sa.Column("from_seq", sa.Integer(), nullable=False),
        sa.Column("to_seq", sa.Integer(), nullable=False),
        sa.Column("body_encrypted", sa.LargeBinary(), nullable=False),
        sa.Column("key_id", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "from_seq >= 1 AND to_seq >= from_seq",
            name=op.f("ck_tbl_conversation_summaries_seq_range"),
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["tbl_conversations.id"],
            name=op.f("fk_tbl_conversation_summaries_conversation_id_tbl_conversations"),
        ),
        sa.ForeignKeyConstraint(
            ["key_id"],
            ["tbl_data_keys.id"],
            name=op.f("fk_tbl_conversation_summaries_key_id_tbl_data_keys"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_conversation_summaries")),
        sa.UniqueConstraint(
            "conversation_id",
            "from_seq",
            name=op.f("uq_tbl_conversation_summaries_conversation_id_from_seq"),
        ),
    )


def downgrade() -> None:
    op.drop_table("tbl_conversation_summaries")
