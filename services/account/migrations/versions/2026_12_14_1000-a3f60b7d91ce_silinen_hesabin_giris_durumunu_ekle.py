"""Silinen hesabın giriş durumunu ekle

Revision ID: a3f60b7d91ce
Revises: 6182d5e7cc08
Create Date: 2026-12-14 10:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a3f60b7d91ce"
down_revision: str | Sequence[str] | None = "6182d5e7cc08"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tbl_users", sa.Column("identity_closed_at", sa.DateTime(timezone=True), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("tbl_users", "identity_closed_at")
