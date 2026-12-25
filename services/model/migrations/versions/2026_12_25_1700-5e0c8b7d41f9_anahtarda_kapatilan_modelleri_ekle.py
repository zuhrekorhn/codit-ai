"""tbl_provider_key_closed_models tablosunu ekle

Revision ID: 5e0c8b7d41f9
Revises: c81f5d3a7e26
Create Date: 2026-12-25 17:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5e0c8b7d41f9"
down_revision: str | Sequence[str] | None = "c81f5d3a7e26"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "tbl_provider_key_closed_models"


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("key_id", sa.UUID(), nullable=False),
        sa.Column("model_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("key_id", "model_id", name=op.f(f"pk_{TABLE}")),
        sa.ForeignKeyConstraint(
            ["key_id"], ["tbl_provider_keys.id"], name=op.f(f"fk_{TABLE}_key_id_tbl_provider_keys")
        ),
        sa.ForeignKeyConstraint(
            ["model_id"], ["tbl_models.id"], name=op.f(f"fk_{TABLE}_model_id_tbl_models")
        ),
    )


def downgrade() -> None:
    op.drop_table(TABLE)
