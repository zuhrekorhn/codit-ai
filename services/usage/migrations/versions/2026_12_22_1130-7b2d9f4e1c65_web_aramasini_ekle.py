"""Kayda ve günlük özete web araması sayısını ve ücretini ekle

Revision ID: 7b2d9f4e1c65
Revises: 3c8e1f6a2d94
Create Date: 2026-12-22 11:30:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7b2d9f4e1c65"
down_revision: str | Sequence[str] | None = "3c8e1f6a2d94"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RECORDS = "tbl_usage_records"
DAILY = "tbl_usage_daily"


def upgrade() -> None:
    # Arama henüz hiç yapılmadı, eski satırlarda 0 doğrudur.
    for table in (RECORDS, DAILY):
        op.add_column(
            table, sa.Column("web_search_calls", sa.Integer(), server_default="0", nullable=False)
        )
        op.add_column(
            table, sa.Column("web_search_cost", sa.BigInteger(), server_default="0", nullable=False)
        )
    op.add_column(RECORDS, sa.Column("web_search_per_call", sa.BigInteger(), nullable=True))
    op.create_check_constraint(
        op.f("ck_tbl_usage_records_web_search"),
        RECORDS,
        "web_search_calls >= 0 AND web_search_per_call >= 0"
        " AND web_search_cost >= 0 AND web_search_cost <= cost"
        " AND (web_search_calls = 0) = (web_search_per_call IS NULL)",
    )
    op.create_check_constraint(
        op.f("ck_tbl_usage_daily_web_search"),
        DAILY,
        "web_search_calls >= 0 AND web_search_cost >= 0 AND web_search_cost <= total_cost",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_tbl_usage_daily_web_search"), DAILY, type_="check")
    op.drop_constraint(op.f("ck_tbl_usage_records_web_search"), RECORDS, type_="check")
    op.drop_column(RECORDS, "web_search_per_call")
    for table in (RECORDS, DAILY):
        op.drop_column(table, "web_search_cost")
        op.drop_column(table, "web_search_calls")
