"""Şikâyete bakıldı işaretini ve admin denetim kaydını ekle

Revision ID: f4c61b9e2d08
Revises: d7f2a81c6e35
Create Date: 2026-12-27 08:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from codit_platform.audit import create_audit_logs_table, drop_audit_logs_table

revision: str = "f4c61b9e2d08"
down_revision: str | Sequence[str] | None = "d7f2a81c6e35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "tbl_message_reports"
INDEX = "ix_tbl_message_reports_created_at_message_id"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f(INDEX), TABLE, ["created_at", "message_id"])
    create_audit_logs_table()


def downgrade() -> None:
    drop_audit_logs_table()
    op.drop_index(op.f(INDEX), table_name=TABLE)
    op.drop_column(TABLE, "reviewed_at")
