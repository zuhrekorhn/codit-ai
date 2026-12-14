"""Onay geçmişi tablosunu ekle

Revision ID: 6182d5e7cc08
Revises: 489dc6c67e83
Create Date: 2026-12-14 06:53:22.687709+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "6182d5e7cc08"
down_revision: str | Sequence[str] | None = "489dc6c67e83"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_consents",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("consent_type", sa.Text(), nullable=False),
        sa.Column("document_version", sa.Text(), nullable=False),
        sa.Column("granted", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "consent_type IN ('terms', 'privacy_notice', 'product_improvement', "
            "'cross_border_transfer', 'marketing')",
            name=op.f("ck_tbl_consents_consent_type"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["tbl_users.id"], name=op.f("fk_tbl_consents_user_id_tbl_users")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_consents")),
    )
    op.create_index(
        "ix_tbl_consents_latest",
        "tbl_consents",
        ["user_id", "consent_type", sa.literal_column("created_at DESC")],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_tbl_consents_latest", table_name="tbl_consents")
    op.drop_table("tbl_consents")
