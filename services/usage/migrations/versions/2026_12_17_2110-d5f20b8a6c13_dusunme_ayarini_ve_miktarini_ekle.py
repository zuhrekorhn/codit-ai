"""Kullanım kaydına düşünme ayarını ve miktarını ekle

Revision ID: d5f20b8a6c13
Revises: c47a1e93d052
Create Date: 2026-12-17 21:10:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d5f20b8a6c13"
down_revision: str | Sequence[str] | None = "c47a1e93d052"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RULE = "ck_tbl_usage_records_not_negative"
AMOUNTS = (
    "input_tokens, output_tokens, unit_count, input_per_mtok, output_per_mtok,"
    " unit_price, cost, latency_ms, cached_input_tokens, cache_write_tokens,"
    " cache_read_per_mtok, cache_write_per_mtok"
)


def upgrade() -> None:
    # Eski kayıtlarda boş kalır, o cevapların ayarı ve düşünme miktarı bilinmiyor.
    op.add_column("tbl_usage_records", sa.Column("reasoning_effort", sa.Text(), nullable=True))
    op.add_column("tbl_usage_records", sa.Column("reasoning_tokens", sa.Integer(), nullable=True))
    _replace_rule(f"{AMOUNTS}, reasoning_tokens")


def downgrade() -> None:
    _replace_rule(AMOUNTS)
    op.drop_column("tbl_usage_records", "reasoning_tokens")
    op.drop_column("tbl_usage_records", "reasoning_effort")


def _replace_rule(amounts: str) -> None:
    """Eksi sayı kuralını verilen sütunlarla yeniden yazar."""
    op.drop_constraint(op.f(RULE), "tbl_usage_records", type_="check")
    op.create_check_constraint(op.f(RULE), "tbl_usage_records", f"LEAST({amounts}) >= 0")
