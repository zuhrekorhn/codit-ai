"""Günlük özete önbellek token'larını ve kazancını ekle

Revision ID: 4e8b1d7c2f60
Revises: 9c3f7a1e5d84
Create Date: 2026-12-22 23:30:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "4e8b1d7c2f60"
down_revision: str | Sequence[str] | None = "9c3f7a1e5d84"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DAILY = "tbl_usage_daily"
COLUMNS = ("cacheable_input_tokens", "cached_input_tokens", "cache_write_tokens", "cache_saving")
# Eski günler ham kayıtlardan dolar. Kural domain/usage_record.py'deki cache ile aynıdır: boş
# önbellek fiyatı giriş fiyatı sayılır, kazanç her kayıtta aşağı yuvarlanır. SQL'de tam sayı bölmesi
# eksi sayıyı yukarı yuvarladığı için floor kullanılır.
FILL_DAYS = """
UPDATE tbl_usage_daily AS day SET
    cacheable_input_tokens = total.input_tokens,
    cached_input_tokens = total.read_tokens,
    cache_write_tokens = total.write_tokens,
    cache_saving = total.saving
FROM (
    SELECT (occurred_at AT TIME ZONE 'Europe/Istanbul')::date AS usage_date,
        workspace_id,
        model_id,
        sum(input_tokens) AS input_tokens,
        sum(cached_input_tokens) AS read_tokens,
        sum(COALESCE(cache_write_tokens, 0)) AS write_tokens,
        sum(floor((
            cached_input_tokens::numeric
                * (input_per_mtok - COALESCE(cache_read_per_mtok, input_per_mtok))
            - COALESCE(cache_write_tokens, 0)::numeric
                * (COALESCE(cache_write_per_mtok, input_per_mtok) - input_per_mtok)
        ) / 1000000)) AS saving
    FROM tbl_usage_records
    WHERE cached_input_tokens IS NOT NULL AND NOT usage_estimated AND input_tokens IS NOT NULL
    GROUP BY 1, 2, 3
) AS total
WHERE day.usage_date = total.usage_date
    AND day.workspace_id IS NOT DISTINCT FROM total.workspace_id
    AND day.model_id IS NOT DISTINCT FROM total.model_id
"""


def upgrade() -> None:
    for name in COLUMNS:
        op.add_column(DAILY, sa.Column(name, sa.BigInteger(), server_default="0", nullable=False))
    op.execute(FILL_DAYS)
    op.create_check_constraint(
        op.f("ck_tbl_usage_daily_cache_tokens"),
        DAILY,
        "LEAST(cacheable_input_tokens, cached_input_tokens, cache_write_tokens) >= 0",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_tbl_usage_daily_cache_tokens"), DAILY, type_="check")
    for name in COLUMNS:
        op.drop_column(DAILY, name)
