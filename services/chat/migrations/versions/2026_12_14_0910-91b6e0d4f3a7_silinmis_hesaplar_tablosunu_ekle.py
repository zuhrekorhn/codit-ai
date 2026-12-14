"""Silinmiş hesaplar tablosunu ekle

Revision ID: 91b6e0d4f3a7
Revises: 5d0c9f27ab14
Create Date: 2026-12-14 09:10:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "91b6e0d4f3a7"
down_revision: str | Sequence[str] | None = "5d0c9f27ab14"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_deleted_accounts",
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "deleted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("workspace_id", name=op.f("pk_tbl_deleted_accounts")),
    )


def downgrade() -> None:
    op.drop_table("tbl_deleted_accounts")
