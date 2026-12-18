"""Platform giderini, tahmini tutarı ve nedenlerini ekle

Revision ID: e8a4c2d71b96
Revises: d5f20b8a6c13
Create Date: 2026-12-18 09:30:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e8a4c2d71b96"
down_revision: str | Sequence[str] | None = "d5f20b8a6c13"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RECORDS = "tbl_usage_records"
DAILY = "tbl_usage_daily"
RECORD_AMOUNTS = (
    "input_tokens, output_tokens, unit_count, input_per_mtok, output_per_mtok,"
    " unit_price, cost, latency_ms, cached_input_tokens, cache_write_tokens,"
    " cache_read_per_mtok, cache_write_per_mtok, reasoning_tokens"
)
DAY_AMOUNTS = "request_count, failed_count, input_tokens, output_tokens, unit_count, total_cost"

# domain/cost.py'deki split_cost ve missing_notes ile aynı kural (tests/test_cost.py).
FILL_RECORDS = """
UPDATE tbl_usage_records SET
    platform_cost = CASE
        WHEN status = 'failed' OR trial_session_id IS NOT NULL THEN cost ELSE 0 END,
    estimated_cost = CASE WHEN usage_estimated THEN cost ELSE 0 END,
    cost_notes = array_remove(ARRAY[
        CASE WHEN usage_estimated AND NOT (status = 'failed' AND output_tokens IS NULL)
            THEN 'counted_text' END,
        CASE WHEN fallback_from_model_id IS NOT NULL THEN 'failed_attempt' END,
        CASE WHEN fallback_from_model_id IS NOT NULL
            OR (status = 'failed' AND output_tokens IS NULL)
            OR (usage_estimated AND reasoning_effort IS DISTINCT FROM 'none')
            OR (finish_reason = 'cancelled' AND input_tokens = 0 AND output_tokens = 0)
            THEN 'cost_unknown' END
    ], NULL)
"""
# Misafirin workspace_id'si, modelsiz hatanın model_id'si boştur. "=" onları atlardı.
FILL_DAYS = """
UPDATE tbl_usage_daily AS day SET
    platform_cost = total.platform_cost,
    estimated_cost = total.estimated_cost,
    unknown_cost_count = total.unknown_cost_count
FROM (
    SELECT (occurred_at AT TIME ZONE 'Europe/Istanbul')::date AS usage_date,
        workspace_id, model_id,
        sum(platform_cost) AS platform_cost,
        sum(estimated_cost) AS estimated_cost,
        count(*) FILTER (WHERE 'cost_unknown' = ANY (cost_notes)) AS unknown_cost_count
    FROM tbl_usage_records GROUP BY 1, 2, 3
) AS total
WHERE day.usage_date = total.usage_date
    AND day.workspace_id IS NOT DISTINCT FROM total.workspace_id
    AND day.model_id IS NOT DISTINCT FROM total.model_id
"""
# Özet ile ham kayıt uyuşmuyorsa migration geri alınır, yanlış toplam kalmaz.
CHECK_TOTALS = """
DO $$ BEGIN
    IF (SELECT (COALESCE(sum(total_cost), 0), COALESCE(sum(platform_cost), 0),
            COALESCE(sum(estimated_cost), 0), COALESCE(sum(unknown_cost_count), 0))
        FROM tbl_usage_daily)
    IS DISTINCT FROM
        (SELECT (COALESCE(sum(cost), 0), COALESCE(sum(platform_cost), 0),
            COALESCE(sum(estimated_cost), 0),
            count(*) FILTER (WHERE 'cost_unknown' = ANY (cost_notes)))
        FROM tbl_usage_records)
    THEN RAISE EXCEPTION 'tbl_usage_daily does not match tbl_usage_records';
    END IF;
END $$
"""


def upgrade() -> None:
    _drop_rules(DAILY, "lost_cost", "not_negative")
    op.alter_column(DAILY, "lost_cost", new_column_name="platform_cost")
    _drop_rules(RECORDS, "not_negative")
    # Varsayılan değer yalnızca eski satırlar içindir, sonda kaldırılır. Kalsaydı güncellenmemiş
    # bir worker'ın kaydı tutarı kesinmiş gibi görünürdü.
    for table, column, kind in (
        (RECORDS, "platform_cost", sa.BigInteger()),
        (RECORDS, "estimated_cost", sa.BigInteger()),
        (DAILY, "estimated_cost", sa.BigInteger()),
        (DAILY, "unknown_cost_count", sa.Integer()),
    ):
        op.add_column(table, sa.Column(column, kind, nullable=False, server_default="0"))
    op.add_column(
        RECORDS,
        sa.Column("cost_notes", postgresql.ARRAY(sa.Text()), nullable=False, server_default="{}"),
    )
    op.execute(FILL_RECORDS)
    op.execute(FILL_DAYS)
    op.execute(CHECK_TOTALS)
    for table, column in (
        (RECORDS, "platform_cost"),
        (RECORDS, "estimated_cost"),
        (RECORDS, "cost_notes"),
        (DAILY, "estimated_cost"),
        (DAILY, "unknown_cost_count"),
    ):
        op.alter_column(table, column, server_default=None)
    _add_rules(
        RECORDS,
        platform_cost="platform_cost <= cost",
        estimated_cost="estimated_cost <= cost",
        not_negative=f"LEAST({RECORD_AMOUNTS}, platform_cost, estimated_cost) >= 0",
    )
    _add_rules(
        DAILY,
        platform_cost="platform_cost <= total_cost",
        estimated_cost="estimated_cost <= total_cost",
        unknown_cost_count="unknown_cost_count <= request_count",
        not_negative=(
            f"LEAST({DAY_AMOUNTS}, platform_cost, estimated_cost, unknown_cost_count) >= 0"
        ),
    )


def downgrade() -> None:
    # Özet, sütunun eski anlamına döner: yalnızca hata veren kayıtların maliyeti.
    _drop_rules(DAILY, "platform_cost", "estimated_cost", "unknown_cost_count", "not_negative")
    _drop_rules(RECORDS, "platform_cost", "estimated_cost", "not_negative")
    op.execute("UPDATE tbl_usage_records SET platform_cost = 0 WHERE status <> 'failed'")
    op.execute(FILL_DAYS)
    op.drop_column(DAILY, "unknown_cost_count")
    op.drop_column(DAILY, "estimated_cost")
    op.alter_column(DAILY, "platform_cost", new_column_name="lost_cost")
    for column in ("cost_notes", "estimated_cost", "platform_cost"):
        op.drop_column(RECORDS, column)
    _add_rules(RECORDS, not_negative=f"LEAST({RECORD_AMOUNTS}) >= 0")
    _add_rules(
        DAILY,
        lost_cost="lost_cost <= total_cost",
        not_negative=f"LEAST({DAY_AMOUNTS}, lost_cost) >= 0",
    )


def _drop_rules(table: str, *names: str) -> None:
    for name in names:
        op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")


def _add_rules(table: str, **rules: str) -> None:
    for name, rule in rules.items():
        op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, rule)
