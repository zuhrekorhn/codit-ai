"""İşlenmiş olaylar tablosunu ekle

Revision ID: 5d0c9f27ab14
Revises: 7e2b94d1c3a8
Create Date: 2026-12-14 08:50:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "5d0c9f27ab14"
down_revision: str | Sequence[str] | None = "7e2b94d1c3a8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_processed_events",
        sa.Column("event_id", sa.UUID(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column(
            "processed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("event_id", name=op.f("pk_tbl_processed_events")),
    )


def downgrade() -> None:
    op.drop_table("tbl_processed_events")
