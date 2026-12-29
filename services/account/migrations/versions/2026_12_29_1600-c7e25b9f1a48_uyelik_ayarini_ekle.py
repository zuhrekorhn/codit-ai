"""Üyeliğin kime açık olduğunu tutan tabloyu ekle

Revision ID: c7e25b9f1a48
Revises: f4a81c6e2d93
Create Date: 2026-12-29 16:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c7e25b9f1a48"
down_revision: str | Sequence[str] | None = "f4a81c6e2d93"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_signup_settings",
        sa.Column("id", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("open_to", sa.Text(), nullable=False),
        sa.Column("domains", sa.ARRAY(sa.Text()), nullable=False),
        sa.CheckConstraint("id", name=op.f("ck_tbl_signup_settings_single_row")),
        sa.CheckConstraint(
            "open_to IN ('everyone', 'domains')", name=op.f("ck_tbl_signup_settings_open_to")
        ),
        sa.CheckConstraint(
            "cardinality(domains) <= 20 AND (open_to = 'everyone' OR cardinality(domains) >= 1)",
            name=op.f("ck_tbl_signup_settings_domains"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_signup_settings")),
    )
    # Bugünkü davranış: herkes üye olabilir.
    op.execute("INSERT INTO tbl_signup_settings (open_to, domains) VALUES ('everyone', '{}')")


def downgrade() -> None:
    op.drop_table("tbl_signup_settings")
