"""Sağlayıcı anahtarlarının kimliğini ve adını tutan tabloyu ekle

Revision ID: a4c7e19f5b30
Revises: 3f9d6b2e8a14
Create Date: 2026-12-25 12:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a4c7e19f5b30"
down_revision: str | Sequence[str] | None = "3f9d6b2e8a14"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_provider_keys",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("slot", sa.Integer(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("removed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "provider IN ('openai', 'anthropic', 'google', 'deepseek')",
            name=op.f("ck_tbl_provider_keys_provider"),
        ),
        sa.CheckConstraint("slot BETWEEN 1 AND 3", name=op.f("ck_tbl_provider_keys_slot")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_provider_keys")),
    )
    op.create_index(
        op.f("ix_tbl_provider_keys_provider_slot"),
        "tbl_provider_keys",
        ["provider", "slot"],
        unique=True,
        postgresql_where=sa.text("removed_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_table("tbl_provider_keys")
