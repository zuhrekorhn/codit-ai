"""Görsel modelinin boyut tablosunu (tbl_model_image_options) ekle

Revision ID: b64d92483e24
Revises: c7a51e08d946
Create Date: 2026-12-21 01:00:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b64d92483e24"
down_revision: str | Sequence[str] | None = "c7a51e08d946"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Boyut tablosunun FK'si (id, kind) çiftine bakar. id zaten benzersiz, kural yalnızca FK için.
    op.create_unique_constraint(op.f("uq_tbl_models_id_kind"), "tbl_models", ["id", "kind"])
    # Var olan görsel modellerinin satırı yok. Tablo dolana kadar açılamaz ve tahmin alamazlar.
    op.create_table(
        "tbl_model_image_options",
        sa.Column("model_id", sa.UUID(), nullable=False),
        sa.Column("aspect", sa.Text(), nullable=False),
        sa.Column("quality", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), server_default="image", nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("expected_output_tokens", sa.Integer(), nullable=True),
        sa.Column("measured", sa.Boolean(), nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("updated_by", sa.UUID(), nullable=False),
        sa.CheckConstraint("kind = 'image'", name=op.f("ck_tbl_model_image_options_kind")),
        sa.CheckConstraint(
            "aspect IN ('square', 'landscape', 'portrait')",
            name=op.f("ck_tbl_model_image_options_aspect"),
        ),
        sa.CheckConstraint(
            "quality IN ('low', 'medium')", name=op.f("ck_tbl_model_image_options_quality")
        ),
        sa.CheckConstraint(
            "(aspect = 'square' AND width > 0 AND width = height)"
            " OR (aspect = 'landscape' AND height > 0 AND width > height)"
            " OR (aspect = 'portrait' AND width > 0 AND width < height)",
            name=op.f("ck_tbl_model_image_options_shape"),
        ),
        sa.CheckConstraint(
            "expected_output_tokens IS NULL OR expected_output_tokens > 0",
            name=op.f("ck_tbl_model_image_options_expected_output_tokens"),
        ),
        sa.CheckConstraint(
            "NOT measured OR expected_output_tokens IS NOT NULL",
            name=op.f("ck_tbl_model_image_options_measured"),
        ),
        sa.ForeignKeyConstraint(
            ["model_id", "kind"],
            ["tbl_models.id", "tbl_models.kind"],
            name=op.f("fk_tbl_model_image_options_model_id_kind_tbl_models"),
        ),
        sa.PrimaryKeyConstraint(
            "model_id", "aspect", "quality", name=op.f("pk_tbl_model_image_options")
        ),
    )


def downgrade() -> None:
    op.drop_table("tbl_model_image_options")
    op.drop_constraint(op.f("uq_tbl_models_id_kind"), "tbl_models")
