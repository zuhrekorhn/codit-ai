"""rezervin ref_id sutunu bosaltilabilir

Revision ID: db14667feed2
Revises: 1b06b57b0847
Create Date: 2026-12-19 10:41:21.720486+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "db14667feed2"
down_revision: str | Sequence[str] | None = "1b06b57b0847"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("tbl_credit_reservations", "ref_id", existing_type=sa.UUID(), nullable=True)
    op.create_check_constraint(
        op.f("ck_tbl_credit_reservations_ref_id"),
        "tbl_credit_reservations",
        "status <> 'open' OR ref_id IS NOT NULL",
    )


def downgrade() -> None:
    # Boşaltılmış satır varsa burası hata verir. Silinen numara geri getirilemez.
    op.drop_constraint(op.f("ck_tbl_credit_reservations_ref_id"), "tbl_credit_reservations")
    op.alter_column("tbl_credit_reservations", "ref_id", existing_type=sa.UUID(), nullable=False)
