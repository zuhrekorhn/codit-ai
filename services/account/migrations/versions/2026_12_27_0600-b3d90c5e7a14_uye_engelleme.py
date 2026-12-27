"""Üye engellemeyi ve admin denetim kaydını ekle

Revision ID: b3d90c5e7a14
Revises: e7b2c94d1f08
Create Date: 2026-12-27 06:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from codit_platform.audit import create_audit_logs_table, drop_audit_logs_table

revision: str = "b3d90c5e7a14"
down_revision: str | Sequence[str] | None = "e7b2c94d1f08"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("tbl_users", sa.Column("blocked_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "tbl_users",
        sa.Column(
            "is_block_pending", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
    )
    create_audit_logs_table()


def downgrade() -> None:
    drop_audit_logs_table()
    op.drop_column("tbl_users", "is_block_pending")
    op.drop_column("tbl_users", "blocked_at")
