"""tbl_deleted_conversations tablosunu ekle

Revision ID: c4f1a7e2b958
Revises: 9b2e4d6f8a13
Create Date: 2026-12-21 17:00:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4f1a7e2b958"
down_revision: str | Sequence[str] | None = "9b2e4d6f8a13"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "tbl_deleted_conversations"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("conversation_id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column(
            "deleted_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("conversation_id", name=op.f("pk_tbl_deleted_conversations")),
    )
    op.create_index(op.f("ix_tbl_deleted_conversations_deleted_at"), TABLE, ["deleted_at"])


def downgrade() -> None:
    op.drop_index(op.f("ix_tbl_deleted_conversations_deleted_at"), table_name=TABLE)
    op.drop_table(TABLE)
