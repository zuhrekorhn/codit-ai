"""Silinmiş hesaplar tablosunu ekle

Revision ID: c47a1e93d052
Revises: b3d81f6c4e27
Create Date: 2026-12-14 08:40:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c47a1e93d052"
down_revision: str | Sequence[str] | None = "b3d81f6c4e27"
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
