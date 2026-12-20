"""tbl_spendings'e occurred_at sütununu ekle

Revision ID: 9b3e5d71c0a4
Revises: 7d2f90b4e6a1
Create Date: 2026-12-20 17:00:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9b3e5d71c0a4"
down_revision: str | Sequence[str] | None = "7d2f90b4e6a1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Eski satırlar boş kalır. Yeni sürüm kurulurken çalışan eski worker da bu sütunu yazmaz.
    op.add_column(
        "tbl_spendings", sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("tbl_spendings", "occurred_at")
