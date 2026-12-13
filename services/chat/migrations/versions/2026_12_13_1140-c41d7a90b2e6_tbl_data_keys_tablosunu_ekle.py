"""tbl_data_keys tablosunu ekle, şifreli sütunları anahtarına bağla

Revision ID: c41d7a90b2e6
Revises: f8bfc6bf3259
Create Date: 2026-12-13 11:40:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c41d7a90b2e6"
down_revision: str | Sequence[str] | None = "f8bfc6bf3259"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_data_keys",
        sa.Column("id", sa.Text(), nullable=False),
        sa.Column("wrapped_key", sa.LargeBinary(), nullable=False),
        sa.Column("master_key_id", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("retired_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('active', 'retired')", name=op.f("ck_tbl_data_keys_status")),
        sa.CheckConstraint(
            "(status = 'retired') = (retired_at IS NOT NULL)",
            name=op.f("ck_tbl_data_keys_retired_at"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_data_keys")),
    )
    op.create_index(
        "uq_tbl_data_keys_active",
        "tbl_data_keys",
        ["status"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_foreign_key(
        op.f("fk_tbl_conversations_title_key_id_tbl_data_keys"),
        "tbl_conversations",
        "tbl_data_keys",
        ["title_key_id"],
        ["id"],
    )
    op.create_foreign_key(
        op.f("fk_tbl_message_contents_key_id_tbl_data_keys"),
        "tbl_message_contents",
        "tbl_data_keys",
        ["key_id"],
        ["id"],
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("fk_tbl_message_contents_key_id_tbl_data_keys"),
        "tbl_message_contents",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("fk_tbl_conversations_title_key_id_tbl_data_keys"),
        "tbl_conversations",
        type_="foreignkey",
    )
    op.drop_index(
        "uq_tbl_data_keys_active",
        table_name="tbl_data_keys",
        postgresql_where=sa.text("status = 'active'"),
    )
    op.drop_table("tbl_data_keys")
