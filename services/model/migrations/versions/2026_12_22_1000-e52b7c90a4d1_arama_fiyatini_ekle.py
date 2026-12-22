"""Web aramasının fiyat sütununu ekle

Revision ID: e52b7c90a4d1
Revises: 9d4e2a71c3f8
Create Date: 2026-12-22 10:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e52b7c90a4d1"
down_revision: str | Sequence[str] | None = "9d4e2a71c3f8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Eski fiyatlarda boş kalır, yani arama kapalı başlar.
    op.add_column("tbl_model_prices", sa.Column("web_search_per_call", sa.BigInteger()))
    op.create_check_constraint(
        op.f("ck_tbl_model_prices_web_search"),
        "tbl_model_prices",
        "web_search_per_call IS NULL OR (input_per_mtok IS NOT NULL AND web_search_per_call >= 0)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_tbl_model_prices_web_search"), "tbl_model_prices")
    op.drop_column("tbl_model_prices", "web_search_per_call")
