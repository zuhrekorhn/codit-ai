"""hoş geldin kredisinin ayarını ve kredi kapalıyken gelen alanları tutan tabloları ekle

Revision ID: e2b7c40d91fa
Revises: 5a1c8e3f7b20
Create Date: 2026-12-27 10:00:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e2b7c40d91fa"
down_revision: str | Sequence[str] | None = "5a1c8e3f7b20"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_welcome_settings",
        sa.Column("id", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("amount_millicredits", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("id", name=op.f("ck_tbl_welcome_settings_single_row")),
        sa.CheckConstraint(
            "amount_millicredits > 0", name=op.f("ck_tbl_welcome_settings_amount_positive")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_welcome_settings")),
    )
    # Bugüne kadarki davranış: her yeni üyeye 500 kredi.
    op.execute(
        "INSERT INTO tbl_welcome_settings (is_enabled, amount_millicredits) VALUES (true, 500000)"
    )
    op.create_table(
        "tbl_welcome_skips",
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("workspace_id", name=op.f("pk_tbl_welcome_skips")),
    )


def downgrade() -> None:
    op.drop_table("tbl_welcome_skips")
    op.drop_table("tbl_welcome_settings")
