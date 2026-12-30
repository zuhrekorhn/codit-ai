"""Misafirin yazma ayarını ve günlük sınırlarını tutan tabloyu ekle

Revision ID: f4a81c6e2d93
Revises: b3d90c5e7a14
Create Date: 2026-12-29 10:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f4a81c6e2d93"
down_revision: str | Sequence[str] | None = "b3d90c5e7a14"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_trial_settings",
        sa.Column("id", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("is_open", sa.Boolean(), nullable=False),
        sa.Column("messages_per_device", sa.Integer(), nullable=False),
        sa.Column("messages_per_ip", sa.Integer(), nullable=False),
        sa.Column("daily_cap", sa.Integer(), nullable=False),
        sa.CheckConstraint("id", name=op.f("ck_tbl_trial_settings_single_row")),
        sa.CheckConstraint(
            "messages_per_device BETWEEN 1 AND 20",
            name=op.f("ck_tbl_trial_settings_messages_per_device"),
        ),
        sa.CheckConstraint(
            "messages_per_ip BETWEEN 1 AND 500",
            name=op.f("ck_tbl_trial_settings_messages_per_ip"),
        ),
        sa.CheckConstraint(
            "daily_cap BETWEEN 1 AND 5000", name=op.f("ck_tbl_trial_settings_daily_cap")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_trial_settings")),
    )
    # Ortam değişkenlerinin varsayılan değerleri. Migration .env dosyasını okuyamaz, bu yüzden
    # misafir kapalı başlar.
    op.execute(
        "INSERT INTO tbl_trial_settings"
        " (is_open, messages_per_device, messages_per_ip, daily_cap) VALUES (false, 1, 10, 200)"
    )


def downgrade() -> None:
    op.drop_table("tbl_trial_settings")
