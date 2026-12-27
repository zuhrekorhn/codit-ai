"""Engellenen istekleri tutan tabloyu ekle

Revision ID: d4e8c1b9f237
Revises: b2d19e4c7a38
Create Date: 2026-12-28 09:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4e8c1b9f237"
down_revision: str | Sequence[str] | None = "b2d19e4c7a38"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHANNELS = ("text", "image_input")
TOPICS = ("sexual", "child_sexual", "violence", "self_harm", "hate")
LEVELS = ("fixed", "low", "medium", "high")


def _values(names: Sequence[str]) -> str:
    return ", ".join(f"'{name}'" for name in names)


def upgrade() -> None:
    op.create_table(
        "tbl_moderation_blocks",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("topic", sa.Text(), nullable=False),
        sa.Column("level", sa.Text(), nullable=False),
        sa.Column("score", sa.Numeric(precision=4, scale=3), nullable=False),
        sa.Column("provider_version", sa.Text(), nullable=False),
        sa.Column(
            "blocked_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            f"channel IN ({_values(CHANNELS)})", name=op.f("ck_tbl_moderation_blocks_channel")
        ),
        sa.CheckConstraint(
            f"topic IN ({_values(TOPICS)})", name=op.f("ck_tbl_moderation_blocks_topic")
        ),
        sa.CheckConstraint(
            f"level IN ({_values(LEVELS)})", name=op.f("ck_tbl_moderation_blocks_level")
        ),
        sa.CheckConstraint(
            "score >= 0 AND score <= 1", name=op.f("ck_tbl_moderation_blocks_score")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_moderation_blocks")),
    )
    # Panelde "bu hafta hangi konularda kaç istek engellendi" sorusu bu sırayla sorulacak.
    op.create_index(
        op.f("ix_tbl_moderation_blocks_blocked_at"),
        "tbl_moderation_blocks",
        ["blocked_at", "channel", "topic"],
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_tbl_moderation_blocks_blocked_at"), "tbl_moderation_blocks")
    op.drop_table("tbl_moderation_blocks")
