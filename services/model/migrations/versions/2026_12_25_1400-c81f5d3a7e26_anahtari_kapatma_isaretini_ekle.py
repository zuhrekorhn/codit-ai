"""Sağlayıcı anahtarına açık olup olmadığını ekle

Revision ID: c81f5d3a7e26
Revises: a4c7e19f5b30
Create Date: 2026-12-25 14:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c81f5d3a7e26"
down_revision: str | Sequence[str] | None = "a4c7e19f5b30"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tbl_provider_keys",
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("tbl_provider_keys", "is_active")
