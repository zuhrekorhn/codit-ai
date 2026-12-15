"""Deneme oturumu tablolarını ekle

Revision ID: d4e7a1b93c52
Revises: c81d25e0f4b6
Create Date: 2026-12-15 11:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4e7a1b93c52"
down_revision: str | Sequence[str] | None = "c81d25e0f4b6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_trial_sessions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("ip_hash", sa.Text(), nullable=False),
        sa.Column("device_hash", sa.Text(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(user_id IS NULL) = (claimed_at IS NULL)", name=op.f("ck_tbl_trial_sessions_claim")
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["tbl_users.id"], name=op.f("fk_tbl_trial_sessions_user_id_tbl_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_trial_sessions")),
    )
    op.create_index(op.f("ix_tbl_trial_sessions_user_id"), "tbl_trial_sessions", ["user_id"])
    op.create_index("ix_tbl_trial_sessions_created_at", "tbl_trial_sessions", ["created_at"])
    op.create_table(
        "tbl_trial_messages",
        sa.Column("message_id", sa.UUID(), nullable=False),
        sa.Column("trial_session_id", sa.UUID(), nullable=False),
        sa.Column("retry_of", sa.UUID(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["trial_session_id"],
            ["tbl_trial_sessions.id"],
            name=op.f("fk_tbl_trial_messages_trial_session_id_tbl_trial_sessions"),
        ),
        sa.ForeignKeyConstraint(
            ["retry_of"],
            ["tbl_trial_messages.message_id"],
            name=op.f("fk_tbl_trial_messages_retry_of_tbl_trial_messages"),
        ),
        sa.PrimaryKeyConstraint("message_id", name=op.f("pk_tbl_trial_messages")),
    )
    op.create_index(
        op.f("ix_tbl_trial_messages_trial_session_id"), "tbl_trial_messages", ["trial_session_id"]
    )
    op.create_index(op.f("ix_tbl_trial_messages_retry_of"), "tbl_trial_messages", ["retry_of"])
    op.create_index("ix_tbl_trial_messages_created_at", "tbl_trial_messages", ["created_at"])


def downgrade() -> None:
    op.drop_table("tbl_trial_messages")
    op.drop_table("tbl_trial_sessions")
