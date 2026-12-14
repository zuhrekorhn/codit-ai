"""Admin denetim kaydı tablosunu ekle

Revision ID: 6f2c9b41d7e8
Revises: 935374c840dd
Create Date: 2026-12-14 13:30:00+00:00
"""

from collections.abc import Sequence

from codit_platform.audit import create_audit_logs_table, drop_audit_logs_table

revision: str = "6f2c9b41d7e8"
down_revision: str | Sequence[str] | None = "935374c840dd"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    create_audit_logs_table()


def downgrade() -> None:
    drop_audit_logs_table()
