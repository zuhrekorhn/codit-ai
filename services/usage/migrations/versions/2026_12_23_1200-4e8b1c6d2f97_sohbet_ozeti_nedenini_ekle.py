"""Kayda sohbet özeti nedenini ekle

Revision ID: 4e8b1c6d2f97
Revises: 4e8b1d7c2f60
Create Date: 2026-12-23 12:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "4e8b1c6d2f97"
down_revision: str | Sequence[str] | None = "4e8b1d7c2f60"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RECORDS = "tbl_usage_records"
NAME = "ck_tbl_usage_records_purpose"
DAILY = "tbl_usage_daily"
UNKNOWN = "ck_tbl_usage_daily_unknown_cost_count"
ADMIN = "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee"


def _replace(purposes: str) -> None:
    op.drop_constraint(op.f(NAME), RECORDS, type_="check")
    op.create_check_constraint(
        op.f(NAME),
        RECORDS,
        f"(source = 'admin') = (purpose IS NOT NULL) AND purpose IN ({purposes})",
    )


def _replace_unknown(rule: str) -> None:
    op.drop_constraint(op.f(UNKNOWN), DAILY, type_="check")
    op.create_check_constraint(op.f(UNKNOWN), DAILY, rule)


def upgrade() -> None:
    _replace("'try', 'eval', 'route', 'summary'")
    # Özet istek sayılmaz ama tutarı eksik kalabilir. Bu yalnızca yönetici satırında olur.
    _replace_unknown(
        f"unknown_cost_count <= request_count OR workspace_id IS NOT DISTINCT FROM '{ADMIN}'"
    )


def downgrade() -> None:
    # Özet kaydı varsa eski kural kurulamaz ve geri dönüş durur. Kayıt silinmez.
    _replace("'try', 'eval', 'route'")
    _replace_unknown("unknown_cost_count <= request_count")
