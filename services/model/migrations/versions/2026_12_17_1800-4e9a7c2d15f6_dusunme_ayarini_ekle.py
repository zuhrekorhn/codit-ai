"""Modelin düşünme ayarını (reasoning_effort) ekle

Revision ID: 4e9a7c2d15f6
Revises: b3d81f5a70c2
Create Date: 2026-12-17 18:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "4e9a7c2d15f6"
down_revision: str | Sequence[str] | None = "b3d81f5a70c2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Var olan modellerin ayarı boş kalır, yani "belirtilmedi" sayılır.
    op.add_column("tbl_models", sa.Column("reasoning_effort", sa.Text()))
    op.create_check_constraint(
        op.f("ck_tbl_models_reasoning_effort"),
        "tbl_models",
        "reasoning_effort IS NULL"
        " OR (kind = 'text' AND reasoning_effort IN ('none', 'low', 'medium'))",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_tbl_models_reasoning_effort"), "tbl_models")
    op.drop_column("tbl_models", "reasoning_effort")
