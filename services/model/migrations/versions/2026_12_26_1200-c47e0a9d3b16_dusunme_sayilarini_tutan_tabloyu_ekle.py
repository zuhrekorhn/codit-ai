"""Biten cevapların düşünme sayılarını tutan tabloyu ekle

Revision ID: c47e0a9d3b16
Revises: 9b3f6a1d52c8
Create Date: 2026-12-26 12:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c47e0a9d3b16"
down_revision: str | Sequence[str] | None = "9b3f6a1d52c8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_thinking_daily",
        sa.Column("model_id", sa.UUID(), nullable=False),
        sa.Column("reasoning_effort", sa.Text(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("answer_count", sa.Integer(), nullable=False),
        sa.Column("thinking_tokens", sa.BigInteger(), nullable=False),
        sa.CheckConstraint(
            "answer_count > 0 AND thinking_tokens >= 0", name=op.f("ck_tbl_thinking_daily_counts")
        ),
        sa.CheckConstraint(
            "reasoning_effort IN ('low', 'medium')",
            name=op.f("ck_tbl_thinking_daily_reasoning_effort"),
        ),
        sa.ForeignKeyConstraint(
            ["model_id"], ["tbl_models.id"], name=op.f("fk_tbl_thinking_daily_model_id_tbl_models")
        ),
        sa.PrimaryKeyConstraint(
            "model_id", "reasoning_effort", "day", name=op.f("pk_tbl_thinking_daily")
        ),
    )
    # Şimdiye kadar kodda duran ortalamalar. Soru seti betiğiyle 17 Aralık'ta ölçüldü, o cevaplar
    # veritabanında yok. Aynı model geçitte "openai/" önekiyle de öneksiz de kayıtlı olabilir.
    op.execute(
        """
        INSERT INTO tbl_thinking_daily
            (model_id, reasoning_effort, day, answer_count, thinking_tokens)
        SELECT m.id, measured.effort, DATE '2026-12-17', measured.answers,
               measured.answers * measured.average
        FROM (VALUES
            ('gpt-6-luna', 'low', 200, 75),
            ('gpt-6.1-terra', 'low', 200, 38),
            ('gpt-6.1-terra', 'medium', 15, 236),
            ('gpt-6.2-sol', 'low', 200, 3)
        ) AS measured (name, effort, answers, average)
        JOIN tbl_models AS m
            ON m.gateway_model_name IN (measured.name, 'openai/' || measured.name)
        """
    )


def downgrade() -> None:
    op.drop_table("tbl_thinking_daily")
