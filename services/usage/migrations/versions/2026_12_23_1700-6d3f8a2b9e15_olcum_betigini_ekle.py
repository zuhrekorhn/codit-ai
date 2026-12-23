"""Kayda ölçüm betiğinin isteğini ve ölçümün adını ekle

Revision ID: 6d3f8a2b9e15
Revises: 4e8b1c6d2f97
Create Date: 2026-12-23 17:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "6d3f8a2b9e15"
down_revision: str | Sequence[str] | None = "4e8b1c6d2f97"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RECORDS = "tbl_usage_records"
PURPOSE = "ck_tbl_usage_records_purpose"
RUN_NAME = "ck_tbl_usage_records_run_name"


def _replace(purposes: str) -> None:
    op.drop_constraint(op.f(PURPOSE), RECORDS, type_="check")
    op.create_check_constraint(
        op.f(PURPOSE),
        RECORDS,
        f"(source = 'admin') = (purpose IS NOT NULL) AND purpose IN ({purposes})",
    )


def upgrade() -> None:
    op.add_column(RECORDS, sa.Column("run_name", sa.Text(), nullable=True))
    _replace("'try', 'eval', 'route', 'summary', 'script'")
    op.create_check_constraint(
        op.f(RUN_NAME),
        RECORDS,
        "(run_name IS NOT NULL) = (purpose IS NOT DISTINCT FROM 'script')",
    )


def downgrade() -> None:
    # Ölçüm kaydı varsa eski kural kurulamaz ve geri dönüş durur. Kayıt silinmez.
    _replace("'try', 'eval', 'route', 'summary'")
    op.drop_constraint(op.f(RUN_NAME), RECORDS, type_="check")
    op.drop_column(RECORDS, "run_name")
