"""Kör okumaları ve kararlarını ekle (#715)

Revision ID: a6d2f4c81e57
Revises: 3c7e1d9a5b60
Create Date: 2026-12-22 18:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a6d2f4c81e57"
down_revision: str | Sequence[str] | None = "3c7e1d9a5b60"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_eval_readings",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("baseline_run_id", sa.UUID(), nullable=False),
        sa.Column("challenger_run_id", sa.UUID(), nullable=False),
        sa.Column("created_by", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "baseline_run_id <> challenger_run_id", name=op.f("ck_tbl_eval_readings_two_runs")
        ),
        sa.ForeignKeyConstraint(
            ["baseline_run_id"],
            ["tbl_eval_runs.id"],
            name=op.f("fk_tbl_eval_readings_baseline_run_id_tbl_eval_runs"),
        ),
        sa.ForeignKeyConstraint(
            ["challenger_run_id"],
            ["tbl_eval_runs.id"],
            name=op.f("fk_tbl_eval_readings_challenger_run_id_tbl_eval_runs"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_eval_readings")),
    )
    op.create_index(
        "uq_tbl_eval_readings_runs",
        "tbl_eval_readings",
        [
            sa.literal_column("LEAST(baseline_run_id, challenger_run_id)"),
            sa.literal_column("GREATEST(baseline_run_id, challenger_run_id)"),
        ],
        unique=True,
    )
    op.create_table(
        "tbl_eval_reading_choices",
        sa.Column("reading_id", sa.UUID(), nullable=False),
        sa.Column("question_id", sa.Text(), nullable=False),
        sa.Column("choice", sa.Text(), nullable=False),
        sa.Column("decided_by", sa.UUID(), nullable=False),
        sa.Column(
            "decided_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "choice IN ('baseline', 'challenger', 'equal')",
            name=op.f("ck_tbl_eval_reading_choices_choice"),
        ),
        sa.ForeignKeyConstraint(
            ["reading_id"],
            ["tbl_eval_readings.id"],
            name=op.f("fk_tbl_eval_reading_choices_reading_id_tbl_eval_readings"),
        ),
        sa.PrimaryKeyConstraint(
            "reading_id", "question_id", name=op.f("pk_tbl_eval_reading_choices")
        ),
    )
    op.create_table(
        "tbl_eval_verdicts",
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("question_id", sa.Text(), nullable=False),
        sa.Column("reading_id", sa.UUID(), nullable=False),
        sa.Column("verdict", sa.Text(), nullable=False),
        sa.Column("decided_by", sa.UUID(), nullable=False),
        sa.Column(
            "decided_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "verdict IN ('correct', 'wrong', 'unknown')", name=op.f("ck_tbl_eval_verdicts_verdict")
        ),
        sa.ForeignKeyConstraint(
            ["reading_id"],
            ["tbl_eval_readings.id"],
            name=op.f("fk_tbl_eval_verdicts_reading_id_tbl_eval_readings"),
        ),
        sa.ForeignKeyConstraint(
            ["run_id", "question_id"],
            ["tbl_eval_answers.run_id", "tbl_eval_answers.question_id"],
            name=op.f("fk_tbl_eval_verdicts_run_id_question_id_tbl_eval_answers"),
        ),
        sa.PrimaryKeyConstraint("run_id", "question_id", name=op.f("pk_tbl_eval_verdicts")),
    )


def downgrade() -> None:
    op.drop_table("tbl_eval_verdicts")
    op.drop_table("tbl_eval_reading_choices")
    op.drop_table("tbl_eval_readings")
