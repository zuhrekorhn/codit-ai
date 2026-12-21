"""Günlük özete görsel sayısını ekle

Revision ID: 3c8e1f6a2d94
Revises: f1b7d3e90c48
Create Date: 2026-12-21 13:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3c8e1f6a2d94"
down_revision: str | Sequence[str] | None = "f1b7d3e90c48"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DAILY = "tbl_usage_daily"
# Sütundan önce yazılmış tamamlanan medya kayıtları (adapters/usage_records.py ile aynı kural).
FILL_DAYS = """
UPDATE tbl_usage_daily AS day SET media_count = total.media_count
FROM (
    SELECT (occurred_at AT TIME ZONE 'Europe/Istanbul')::date AS usage_date,
        workspace_id, model_id, count(*) AS media_count
    FROM tbl_usage_records WHERE source = 'media' AND status = 'completed' GROUP BY 1, 2, 3
) AS total
WHERE day.usage_date = total.usage_date
    AND day.workspace_id IS NOT DISTINCT FROM total.workspace_id
    AND day.model_id IS NOT DISTINCT FROM total.model_id
"""


def upgrade() -> None:
    op.add_column(DAILY, sa.Column("media_count", sa.Integer(), server_default="0", nullable=False))
    op.execute(FILL_DAYS)
    op.create_check_constraint(
        op.f("ck_tbl_usage_daily_media_count"),
        DAILY,
        "media_count >= 0 AND media_count <= request_count - failed_count",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_tbl_usage_daily_media_count"), DAILY, type_="check")
    op.drop_column(DAILY, "media_count")
