"""Üyeliğe kabul edilmeyen kişilerin listesini ekle

Revision ID: a1d64e83c5b7
Revises: c7e25b9f1a48
Create Date: 2026-12-29 17:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a1d64e83c5b7"
down_revision: str | Sequence[str] | None = "c7e25b9f1a48"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_rejected_signups",
        sa.Column("keycloak_sub", sa.Text(), nullable=False),
        sa.Column(
            "rejected_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("keycloak_sub", name=op.f("pk_tbl_rejected_signups")),
    )


def downgrade() -> None:
    op.drop_table("tbl_rejected_signups")
