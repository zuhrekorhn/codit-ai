"""Silinen hesabın kimliğinin silindiği zamanı ekle

Revision ID: c81d25e0f4b6
Revises: a3f60b7d91ce
Create Date: 2026-12-14 11:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c81d25e0f4b6"
down_revision: str | Sequence[str] | None = "a3f60b7d91ce"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tbl_users", sa.Column("identity_erased_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("tbl_users", "identity_erased_at")
