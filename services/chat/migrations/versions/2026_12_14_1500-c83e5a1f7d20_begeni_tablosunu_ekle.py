"""Beğeni tablosunu ekle

Revision ID: c83e5a1f7d20
Revises: 91b6e0d4f3a7
Create Date: 2026-12-14 15:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c83e5a1f7d20"
down_revision: str | Sequence[str] | None = "91b6e0d4f3a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_message_ratings",
        sa.Column("message_id", sa.UUID(), nullable=False),
        sa.Column("rating", sa.Text(), nullable=False),
        sa.Column(
            "rated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "rating IN ('like', 'dislike')", name=op.f("ck_tbl_message_ratings_rating")
        ),
        sa.ForeignKeyConstraint(
            ["message_id"],
            ["tbl_messages.id"],
            name=op.f("fk_tbl_message_ratings_message_id_tbl_messages"),
        ),
        sa.PrimaryKeyConstraint("message_id", name=op.f("pk_tbl_message_ratings")),
    )


def downgrade() -> None:
    op.drop_table("tbl_message_ratings")
