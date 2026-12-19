"""tbl_processed_events tablosunu ekle

Revision ID: 1b06b57b0847
Revises: 64cbed80f3cd
Create Date: 2026-12-19 10:33:48.478943+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "1b06b57b0847"
down_revision: str | Sequence[str] | None = "64cbed80f3cd"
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
    op.create_index(
        "ix_tbl_spendings_workspace_id_open",
        "tbl_spendings",
        ["workspace_id"],
        unique=False,
        postgresql_where=sa.text("status = 'open'"),
    )


def downgrade() -> None:
    op.drop_index(
        "ix_tbl_spendings_workspace_id_open",
        table_name="tbl_spendings",
        postgresql_where=sa.text("status = 'open'"),
    )
    op.drop_table("tbl_processed_events")
