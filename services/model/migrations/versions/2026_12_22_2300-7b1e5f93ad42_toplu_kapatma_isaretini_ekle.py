"""Sağlayıcısıyla birlikte kapatılan modelin işaretini ekle

Revision ID: 7b1e5f93ad42
Revises: d4a7c29e6b18
Create Date: 2026-12-22 23:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7b1e5f93ad42"
down_revision: str | Sequence[str] | None = "d4a7c29e6b18"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NAME = "ck_tbl_models_closed_with_provider"


def upgrade() -> None:
    op.add_column(
        "tbl_models",
        sa.Column(
            "closed_with_provider", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
    )
    op.create_check_constraint(
        op.f(NAME), "tbl_models", "NOT closed_with_provider OR status = 'inactive'"
    )


def downgrade() -> None:
    op.drop_constraint(op.f(NAME), "tbl_models", type_="check")
    op.drop_column("tbl_models", "closed_with_provider")
