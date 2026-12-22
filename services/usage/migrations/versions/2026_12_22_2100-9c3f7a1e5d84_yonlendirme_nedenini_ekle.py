"""Kayda yönlendirme nedenini ekle

Revision ID: 9c3f7a1e5d84
Revises: 5d9a2c7f8e13
Create Date: 2026-12-22 21:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "9c3f7a1e5d84"
down_revision: str | Sequence[str] | None = "5d9a2c7f8e13"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RECORDS = "tbl_usage_records"
NAME = "ck_tbl_usage_records_purpose"


def _replace(purposes: str) -> None:
    op.drop_constraint(op.f(NAME), RECORDS, type_="check")
    op.create_check_constraint(
        op.f(NAME),
        RECORDS,
        f"(source = 'admin') = (purpose IS NOT NULL) AND purpose IN ({purposes})",
    )


def upgrade() -> None:
    _replace("'try', 'eval', 'route'")


def downgrade() -> None:
    # Yönlendirme kaydı varsa eski kural kurulamaz ve geri dönüş durur. Kayıt silinmez.
    _replace("'try', 'eval'")
