"""Yönetici kaydına isteğin nedenini ekle

Revision ID: 5d9a2c7f8e13
Revises: 7b2d9f4e1c65
Create Date: 2026-12-22 15:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5d9a2c7f8e13"
down_revision: str | Sequence[str] | None = "7b2d9f4e1c65"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RECORDS = "tbl_usage_records"


def upgrade() -> None:
    op.add_column(RECORDS, sa.Column("purpose", sa.Text(), nullable=True))
    # Soru seti panelden henüz başlatılamıyordu, eski kayıtların hepsi tek denemedir.
    op.execute("UPDATE tbl_usage_records SET purpose = 'try' WHERE source = 'admin'")
    op.create_check_constraint(
        op.f("ck_tbl_usage_records_purpose"),
        RECORDS,
        "(source = 'admin') = (purpose IS NOT NULL) AND purpose IN ('try', 'eval')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_tbl_usage_records_purpose"), RECORDS, type_="check")
    op.drop_column(RECORDS, "purpose")
