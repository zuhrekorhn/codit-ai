"""tbl_daily_spending tablosunu ekle

Revision ID: 4c8e17a9b2d6
Revises: db14667feed2
Create Date: 2026-12-20 09:00:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "4c8e17a9b2d6"
down_revision: str | Sequence[str] | None = "db14667feed2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COUNTERS = (
    "total_spent_cost",
    "total_reserved_cost",
    "free_spent_cost",
    "free_reserved_cost",
    "free_guest_spent_cost",
)


def upgrade() -> None:
    op.create_table(
        "tbl_daily_spending",
        sa.Column("day", sa.Date(), nullable=False),
        *(
            sa.Column(name, sa.BigInteger(), server_default=sa.text("0"), nullable=False)
            for name in COUNTERS
        ),
        sa.CheckConstraint(
            " AND ".join(f"{name} >= 0" for name in COUNTERS),
            name=op.f("ck_tbl_daily_spending_not_negative"),
        ),
        sa.PrimaryKeyConstraint("day", name=op.f("pk_tbl_daily_spending")),
    )
    # Sonucu beklenen işler sayaçta olmasaydı, sonuçları gelince sayaç eksiye düşerdi. Sayım
    # sürerken yeni iş yazılmasın diye tablo kilitlenir. Eski sürüm sayacı bilmediği için
    # billing ve billing-worker bu migration'dan önce durdurulur.
    op.execute("LOCK TABLE tbl_spendings IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        INSERT INTO tbl_daily_spending
            (day, total_spent_cost, total_reserved_cost, free_spent_cost, free_reserved_cost,
             free_guest_spent_cost)
        SELECT day,
               coalesce(sum(counted_cost) FILTER (WHERE status = 'reported'), 0),
               coalesce(sum(estimated_cost) FILTER (WHERE status = 'open'), 0),
               coalesce(sum(counted_cost) FILTER (WHERE status = 'reported' AND is_free), 0),
               coalesce(sum(estimated_cost) FILTER (WHERE status = 'open' AND is_free), 0),
               coalesce(sum(counted_cost) FILTER (
                   WHERE status = 'reported' AND trial_session_id IS NOT NULL), 0)
        FROM tbl_spendings
        WHERE status <> 'cancelled'
        GROUP BY day
        """
    )


def downgrade() -> None:
    op.drop_table("tbl_daily_spending")
