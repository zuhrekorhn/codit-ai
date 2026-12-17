"""Uzun girişte zamlanan fiyatın sütunlarını ekle

Revision ID: b3d81f5a70c2
Revises: 6f2c9b41d7e8
Create Date: 2026-12-17 12:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b3d81f5a70c2"
down_revision: str | Sequence[str] | None = "6f2c9b41d7e8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PRICES = (
    "long_input_per_mtok",
    "long_output_per_mtok",
    "long_cache_read_per_mtok",
    "long_cache_write_per_mtok",
)


def upgrade() -> None:
    # Boş sütun eklemek var olan satırları değiştirmez, eski fiyatlar zamsız kalır.
    op.add_column("tbl_model_prices", sa.Column("long_above_tokens", sa.Integer()))
    for name in PRICES:
        op.add_column("tbl_model_prices", sa.Column(name, sa.BigInteger()))
    op.create_check_constraint(
        op.f("ck_tbl_model_prices_long_input"),
        "tbl_model_prices",
        "num_nonnulls(long_above_tokens, long_input_per_mtok, long_output_per_mtok,"
        " long_cache_read_per_mtok, long_cache_write_per_mtok) = 0"
        " OR num_nulls(input_per_mtok, long_above_tokens, long_input_per_mtok,"
        " long_output_per_mtok) = 0",
    )
    op.create_check_constraint(
        op.f("ck_tbl_model_prices_long_not_negative"),
        "tbl_model_prices",
        "long_above_tokens > 0 AND long_input_per_mtok >= 0 AND long_output_per_mtok >= 0"
        " AND long_cache_read_per_mtok >= 0 AND long_cache_write_per_mtok >= 0",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_tbl_model_prices_long_not_negative"), "tbl_model_prices")
    op.drop_constraint(op.f("ck_tbl_model_prices_long_input"), "tbl_model_prices")
    for name in reversed(PRICES):
        op.drop_column("tbl_model_prices", name)
    op.drop_column("tbl_model_prices", "long_above_tokens")
