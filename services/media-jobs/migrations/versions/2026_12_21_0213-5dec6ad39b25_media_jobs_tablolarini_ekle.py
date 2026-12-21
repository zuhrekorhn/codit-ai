"""media-jobs tablolarını ekle: işler, dosyalar, iptal izleri, giden kutusu

Revision ID: 5dec6ad39b25
Revises:
Create Date: 2026-12-21 02:13:44.801634+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "5dec6ad39b25"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tbl_deleted_accounts",
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "deleted_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("workspace_id", name=op.f("pk_tbl_deleted_accounts")),
    )
    op.create_table(
        "tbl_job_cancellations",
        sa.Column("message_id", sa.UUID(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("message_id", name=op.f("pk_tbl_job_cancellations")),
    )
    op.create_index(
        op.f("ix_tbl_job_cancellations_created_at"),
        "tbl_job_cancellations",
        ["created_at"],
        unique=False,
    )
    op.create_table(
        "tbl_media_jobs",
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("message_id", sa.UUID(), nullable=False),
        sa.Column("conversation_id", sa.UUID(), nullable=False),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("model_id", sa.UUID(), nullable=False),
        sa.Column("requested_model_id", sa.UUID(), nullable=True),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("gateway_model_name", sa.Text(), nullable=False),
        sa.Column("options", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("size", sa.Text(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("prompt_bytes", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("reservation_id", sa.UUID(), nullable=True),
        sa.Column("max_duration_seconds", sa.Integer(), nullable=False),
        sa.Column("pricing", sa.Text(), nullable=False),
        sa.Column("input_per_mtok", sa.BigInteger(), nullable=True),
        sa.Column("output_per_mtok", sa.BigInteger(), nullable=True),
        sa.Column("unit", sa.Text(), nullable=True),
        sa.Column("unit_price", sa.BigInteger(), nullable=True),
        sa.Column("expected_output_tokens", sa.Integer(), nullable=True),
        sa.Column("typical_input_tokens", sa.Integer(), nullable=True),
        sa.Column("file_id", sa.UUID(), nullable=True),
        sa.Column("estimated_cost", sa.BigInteger(), nullable=False),
        sa.Column("typical_cost", sa.BigInteger(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("cost", sa.BigInteger(), nullable=True),
        sa.Column("platform_cost", sa.BigInteger(), nullable=True),
        sa.Column(
            "cost_notes", sa.ARRAY(sa.Text()), server_default=sa.text("'{}'"), nullable=False
        ),
        sa.Column("usage_estimated", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            (
                "(pricing = 'token' AND input_per_mtok IS NOT NULL AND output_per_mtok "
                "IS NOT NULL AND expected_output_tokens IS NOT NULL AND "
                "typical_input_tokens IS NOT NULL AND unit IS NULL AND unit_price IS "
                "NULL) OR (pricing = 'unit' AND unit IS NOT NULL AND unit_price IS NOT "
                "NULL AND input_per_mtok IS NULL AND output_per_mtok IS NULL AND "
                "expected_output_tokens IS NULL AND typical_input_tokens IS NULL)"
            ),
            name=op.f("ck_tbl_media_jobs_pricing_fields"),
        ),
        sa.CheckConstraint(
            "(status = 'failed') = (error_code IS NOT NULL)",
            name=op.f("ck_tbl_media_jobs_failed_has_error"),
        ),
        sa.CheckConstraint(
            (
                "(status IN ('completed', 'failed')) = (finished_at IS NOT NULL) AND "
                "(finished_at IS NULL) = (cost IS NULL) AND (finished_at IS NULL) = "
                "(platform_cost IS NULL)"
            ),
            name=op.f("ck_tbl_media_jobs_finished_has_cost"),
        ),
        sa.CheckConstraint(
            (
                "(status IN ('reserving', 'reserved') AND started_at IS NULL) OR "
                "(status IN ('running', 'completed') AND started_at IS NOT NULL) OR "
                "(status = 'failed' AND (error_code = 'not_started') = (started_at IS "
                "NULL))"
            ),
            name=op.f("ck_tbl_media_jobs_started_when"),
        ),
        sa.CheckConstraint(
            (
                "error_code IN ('provider_error', 'timeout', 'rejected', 'interrupted',"
                " 'not_started', 'save_failed')"
            ),
            name=op.f("ck_tbl_media_jobs_error_code"),
        ),
        sa.CheckConstraint(
            "error_code IS DISTINCT FROM 'not_started' OR (cost = 0 AND platform_cost = 0)",
            name=op.f("ck_tbl_media_jobs_not_started_free"),
        ),
        sa.CheckConstraint("kind = 'image'", name=op.f("ck_tbl_media_jobs_kind")),
        sa.CheckConstraint("pricing IN ('token', 'unit')", name=op.f("ck_tbl_media_jobs_pricing")),
        sa.CheckConstraint(
            "status IN ('reserving', 'reserved', 'running', 'completed', 'failed')",
            name=op.f("ck_tbl_media_jobs_status"),
        ),
        sa.CheckConstraint(
            "status NOT IN ('reserved', 'running', 'completed') OR reservation_id IS NOT NULL",
            name=op.f("ck_tbl_media_jobs_reservation_when_held"),
        ),
        sa.CheckConstraint(
            "(started_at IS NULL) = (file_id IS NULL)",
            name=op.f("ck_tbl_media_jobs_started_has_file"),
        ),
        sa.CheckConstraint(
            (
                "estimated_cost >= 0 AND typical_cost >= 0 AND (cost IS NULL OR cost >="
                " 0) AND (platform_cost IS NULL OR platform_cost >= 0) AND "
                "(input_tokens IS NULL OR input_tokens >= 0) AND (output_tokens IS NULL"
                " OR output_tokens >= 0) AND (input_per_mtok IS NULL OR input_per_mtok "
                ">= 0) AND (output_per_mtok IS NULL OR output_per_mtok >= 0) AND "
                "(unit_price IS NULL OR unit_price >= 0) AND (expected_output_tokens IS"
                " NULL OR expected_output_tokens >= 0) AND (typical_input_tokens IS "
                "NULL OR typical_input_tokens >= 0)"
            ),
            name=op.f("ck_tbl_media_jobs_non_negative"),
        ),
        sa.CheckConstraint(
            "max_duration_seconds BETWEEN 1 AND 3600",
            name=op.f("ck_tbl_media_jobs_max_duration_seconds"),
        ),
        sa.CheckConstraint(
            "prompt_bytes BETWEEN 1 AND 16000", name=op.f("ck_tbl_media_jobs_prompt_bytes")
        ),
        sa.CheckConstraint(
            "started_at IS NULL OR reservation_id IS NOT NULL",
            name=op.f("ck_tbl_media_jobs_started_reserved"),
        ),
        sa.CheckConstraint(
            "typical_cost <= estimated_cost", name=op.f("ck_tbl_media_jobs_typical_le_estimated")
        ),
        sa.CheckConstraint("width > 0 AND height > 0", name=op.f("ck_tbl_media_jobs_dimensions")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_media_jobs")),
        sa.UniqueConstraint("message_id", name=op.f("uq_tbl_media_jobs_message_id")),
    )
    op.create_index(
        "ix_tbl_media_jobs_created_at_waiting",
        "tbl_media_jobs",
        ["created_at"],
        unique=False,
        postgresql_where=sa.text("status IN ('reserving', 'reserved')"),
    )
    op.create_index(
        "ix_tbl_media_jobs_started_at_running",
        "tbl_media_jobs",
        ["started_at"],
        unique=False,
        postgresql_where=sa.text("status = 'running'"),
    )
    op.create_index(
        op.f("ix_tbl_media_jobs_workspace_id"), "tbl_media_jobs", ["workspace_id"], unique=False
    )
    op.create_table(
        "tbl_outbox",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("event_version", sa.Integer(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("traceparent", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "next_attempt_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_outbox")),
    )
    op.create_index(
        "ix_tbl_outbox_unpublished",
        "tbl_outbox",
        ["next_attempt_at"],
        unique=False,
        postgresql_where=sa.text("published_at IS NULL"),
    )
    op.create_table(
        "tbl_processed_events",
        sa.Column("event_id", sa.UUID(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column(
            "processed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("event_id", name=op.f("pk_tbl_processed_events")),
    )
    op.create_table(
        "tbl_media_files",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("job_id", sa.UUID(), nullable=True),
        sa.Column("workspace_id", sa.UUID(), nullable=False),
        sa.Column("conversation_id", sa.UUID(), nullable=True),
        sa.Column("origin", sa.Text(), nullable=False),
        sa.Column("object_key", sa.Text(), nullable=False),
        sa.Column("content_type", sa.Text(), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("key_encrypted", sa.LargeBinary(), nullable=True),
        sa.Column("master_key_id", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            (
                "(origin = 'generated' AND job_id IS NOT NULL AND conversation_id IS "
                "NOT NULL) OR (origin = 'uploaded' AND job_id IS NULL)"
            ),
            name=op.f("ck_tbl_media_files_origin_links"),
        ),
        sa.CheckConstraint(
            "content_type IN ('image/png', 'image/jpeg', 'image/webp')",
            name=op.f("ck_tbl_media_files_content_type"),
        ),
        sa.CheckConstraint(
            "object_key = workspace_id::text || '/' || id::text",
            name=op.f("ck_tbl_media_files_object_key"),
        ),
        sa.CheckConstraint(
            "origin IN ('generated', 'uploaded')", name=op.f("ck_tbl_media_files_origin")
        ),
        sa.CheckConstraint(
            (
                "(deleted_at IS NULL) = (key_encrypted IS NOT NULL) AND (key_encrypted "
                "IS NULL) = (master_key_id IS NULL)"
            ),
            name=op.f("ck_tbl_media_files_key_state"),
        ),
        sa.CheckConstraint(
            "size_bytes BETWEEN 1 AND 20971520", name=op.f("ck_tbl_media_files_size_bytes")
        ),
        sa.CheckConstraint("width > 0 AND height > 0", name=op.f("ck_tbl_media_files_dimensions")),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["tbl_media_jobs.id"],
            name=op.f("fk_tbl_media_files_job_id_tbl_media_jobs"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tbl_media_files")),
        sa.UniqueConstraint("object_key", name=op.f("uq_tbl_media_files_object_key")),
    )
    op.create_index(
        op.f("ix_tbl_media_files_conversation_id"),
        "tbl_media_files",
        ["conversation_id"],
        unique=False,
    )
    op.create_index(op.f("ix_tbl_media_files_job_id"), "tbl_media_files", ["job_id"], unique=False)
    op.create_index(
        op.f("ix_tbl_media_files_workspace_id"), "tbl_media_files", ["workspace_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_tbl_media_files_workspace_id"), table_name="tbl_media_files")
    op.drop_index(op.f("ix_tbl_media_files_job_id"), table_name="tbl_media_files")
    op.drop_index(op.f("ix_tbl_media_files_conversation_id"), table_name="tbl_media_files")
    op.drop_table("tbl_media_files")
    op.drop_table("tbl_processed_events")
    op.drop_index(
        "ix_tbl_outbox_unpublished",
        table_name="tbl_outbox",
        postgresql_where=sa.text("published_at IS NULL"),
    )
    op.drop_table("tbl_outbox")
    op.drop_index(op.f("ix_tbl_media_jobs_workspace_id"), table_name="tbl_media_jobs")
    op.drop_index(
        "ix_tbl_media_jobs_started_at_running",
        table_name="tbl_media_jobs",
        postgresql_where=sa.text("status = 'running'"),
    )
    op.drop_index(
        "ix_tbl_media_jobs_created_at_waiting",
        table_name="tbl_media_jobs",
        postgresql_where=sa.text("status IN ('reserving', 'reserved')"),
    )
    op.drop_table("tbl_media_jobs")
    op.drop_index(op.f("ix_tbl_job_cancellations_created_at"), table_name="tbl_job_cancellations")
    op.drop_table("tbl_job_cancellations")
    op.drop_table("tbl_deleted_accounts")
