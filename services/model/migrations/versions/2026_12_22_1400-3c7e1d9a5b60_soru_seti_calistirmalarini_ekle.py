"""Soru seti çalıştırmalarını ve sonuçlarını ekle (#695)

Revision ID: 3c7e1d9a5b60
Revises: 1f8c6e3b2a97
Create Date: 2026-12-22 14:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "3c7e1d9a5b60"
down_revision: str | Sequence[str] | None = "1f8c6e3b2a97"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_eval_runs",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("eval_set", sa.Text(), nullable=False),
        sa.Column("set_digest", sa.Text(), nullable=False),
        sa.Column("question_count", sa.Integer(), nullable=False),
        sa.Column("model_id", sa.UUID(), nullable=False),
        sa.Column("gateway_model_name", sa.Text(), nullable=False),
        sa.Column("price_id", sa.UUID(), nullable=False),
        sa.Column("reasoning_effort", sa.Text(), nullable=True),
        sa.Column("system_prompt_version", sa.Integer(), nullable=False),
        sa.Column("max_cost", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.UUID(), nullable=False),
        sa.Column("request_hash", sa.Text(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(status IN ('queued', 'running')) = (finished_at IS NULL)",
            name=op.f("ck_tbl_eval_runs_finished_at"),
        ),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'completed', 'budget_reached', 'cancelled', 'failed')",
            name=op.f("ck_tbl_eval_runs_status"),
        ),
        sa.CheckConstraint(
            "max_cost > 0 AND question_count > 0", name=op.f("ck_tbl_eval_runs_positive")
        ),
        sa.ForeignKeyConstraint(
            ["model_id"], ["tbl_models.id"], name=op.f("fk_tbl_eval_runs_model_id_tbl_models")
        ),
        sa.ForeignKeyConstraint(
            ["price_id"],
            ["tbl_model_prices.id"],
            name=op.f("fk_tbl_eval_runs_price_id_tbl_model_prices"),
        ),
        sa.ForeignKeyConstraint(
            ["system_prompt_version"],
            ["tbl_system_prompts.version"],
            name=op.f("fk_tbl_eval_runs_system_prompt_version_tbl_system_prompts"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_eval_runs")),
        sa.UniqueConstraint(
            "created_by",
            "idempotency_key",
            name=op.f("uq_tbl_eval_runs_created_by_idempotency_key"),
        ),
    )
    op.create_index(
        "ix_tbl_eval_runs_active",
        "tbl_eval_runs",
        ["created_at"],
        unique=False,
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    op.create_index(
        "ix_tbl_eval_runs_newest",
        "tbl_eval_runs",
        [sa.literal_column("created_at DESC"), sa.literal_column("id DESC")],
        unique=False,
    )
    op.create_table(
        "tbl_eval_answers",
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("question_id", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=True),
        sa.Column("outcome", sa.Text(), nullable=True),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("first_text_ms", sa.Integer(), nullable=True),
        sa.Column("total_ms", sa.Integer(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("reasoning_tokens", sa.Integer(), nullable=True),
        sa.Column("cost", sa.BigInteger(), nullable=False),
        sa.Column("asked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(status = 'answered') = (answer IS NOT NULL)"
            " AND (status = 'failed') = (error_code IS NOT NULL)"
            " AND (outcome IS NULL OR status = 'answered')",
            name=op.f("ck_tbl_eval_answers_result"),
        ),
        sa.CheckConstraint(
            "(status = 'asking') = (finished_at IS NULL)",
            name=op.f("ck_tbl_eval_answers_finished_at"),
        ),
        sa.CheckConstraint(
            "outcome IN ('correct', 'wrong', 'unknown', 'review')",
            name=op.f("ck_tbl_eval_answers_outcome"),
        ),
        sa.CheckConstraint(
            "status IN ('asking', 'answered', 'failed')", name=op.f("ck_tbl_eval_answers_status")
        ),
        sa.CheckConstraint(
            "cost >= 0 AND attempts BETWEEN 1 AND 2", name=op.f("ck_tbl_eval_answers_limits")
        ),
        sa.ForeignKeyConstraint(
            ["run_id"], ["tbl_eval_runs.id"], name=op.f("fk_tbl_eval_answers_run_id_tbl_eval_runs")
        ),
        sa.PrimaryKeyConstraint("run_id", "question_id", name=op.f("pk_tbl_eval_answers")),
    )
    op.create_index(
        op.f("ix_tbl_eval_answers_asked_at"), "tbl_eval_answers", ["asked_at"], unique=False
    )


def downgrade() -> None:
    op.drop_table("tbl_eval_answers")
    op.drop_table("tbl_eval_runs")
