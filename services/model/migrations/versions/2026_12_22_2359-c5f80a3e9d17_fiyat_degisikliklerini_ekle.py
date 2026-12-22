"""Listedeki fiyat değişikliklerinin tablosunu ekle (ADR 0019)

Revision ID: c5f80a3e9d17
Revises: 7b1e5f93ad42
Create Date: 2026-12-22 23:59:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "c5f80a3e9d17"
down_revision: str | Sequence[str] | None = "7b1e5f93ad42"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "tbl_model_price_changes"
CHECKS = {
    "status": "status IN ('waiting', 'asking', 'applied', 'rejected', 'withdrawn')",
    "decided_at": "(status IN ('waiting', 'asking')) = (decided_at IS NULL)",
    "rejected_by": "status <> 'rejected' OR decided_by IS NOT NULL",
    "seen": "(seen_at IS NULL) = (seen_by IS NULL)",
}


def _price_id(name: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        [name],
        ["tbl_model_prices.id"],
        name=op.f(f"fk_{TABLE}_{name}_tbl_model_prices"),
        ondelete="SET NULL",
    )


def upgrade() -> None:
    op.add_column("tbl_model_prices", sa.Column("listed_at", sa.DateTime(timezone=True)))
    op.create_table(
        TABLE,
        sa.Column("id", sa.UUID(), server_default=sa.text("uuidv7()"), nullable=False),
        sa.Column("model_id", sa.UUID(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("old_price_id", sa.UUID()),
        sa.Column("new_price_id", sa.UUID()),
        sa.Column("old_amounts", JSONB(), nullable=False),
        sa.Column("new_amounts", JSONB(), nullable=False),
        sa.Column("second_amounts", JSONB()),
        sa.Column("is_confirmed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("decided_by", sa.UUID()),
        sa.Column("seen_at", sa.DateTime(timezone=True)),
        sa.Column("seen_by", sa.UUID()),
        *(
            sa.CheckConstraint(rule, name=op.f(f"ck_{TABLE}_{name}"))
            for name, rule in CHECKS.items()
        ),
        sa.ForeignKeyConstraint(
            ["model_id"], ["tbl_models.id"], name=op.f(f"fk_{TABLE}_model_id_tbl_models")
        ),
        _price_id("old_price_id"),
        _price_id("new_price_id"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{TABLE}")),
    )
    op.create_index(
        "uq_tbl_model_price_changes_open",
        TABLE,
        ["model_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('waiting', 'asking')"),
    )
    op.create_index(
        op.f(f"ix_{TABLE}_model_id_first_seen_at"), TABLE, ["model_id", "first_seen_at"]
    )


def downgrade() -> None:
    op.drop_table(TABLE)
    op.drop_column("tbl_model_prices", "listed_at")
