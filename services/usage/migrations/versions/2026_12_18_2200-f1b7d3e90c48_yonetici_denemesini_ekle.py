"""Yönetici denemesinin kaydını kabul et

Revision ID: f1b7d3e90c48
Revises: e8a4c2d71b96
Create Date: 2026-12-18 22:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "f1b7d3e90c48"
down_revision: str | Sequence[str] | None = "e8a4c2d71b96"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "tbl_usage_records"
TOKENS = "num_nonnulls(input_tokens, output_tokens, input_per_mtok, output_per_mtok)"
UNITS = "num_nonnulls(unit, unit_count, unit_price)"
MEASURED = f"({TOKENS} = 4 AND {UNITS} = 0) OR ({TOKENS} = 0 AND {UNITS} = 3)"
ADMIN = "'eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee'"


def upgrade() -> None:
    _drop_rules("source", "quantity")
    _add_rules(
        source="source IN ('chat', 'media', 'admin')",
        quantity=(
            f"{MEASURED}"
            f" OR ((status = 'failed' OR source = 'admin') AND {TOKENS} = 0 AND {UNITS} = 0)"
        ),
        admin=f"(source = 'admin') = (workspace_id IS NOT DISTINCT FROM {ADMIN})",
    )


def downgrade() -> None:
    # Deneme kaydı varsa eski kural onu reddeder ve geri alma durur. Harcama kaydı silinmez.
    _drop_rules("source", "quantity", "admin")
    _add_rules(
        source="source IN ('chat', 'media')",
        quantity=f"{MEASURED} OR (status = 'failed' AND {TOKENS} = 0 AND {UNITS} = 0)",
    )


def _drop_rules(*names: str) -> None:
    for name in names:
        op.drop_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, type_="check")


def _add_rules(**rules: str) -> None:
    for name, rule in rules.items():
        op.create_check_constraint(op.f(f"ck_{TABLE}_{name}"), TABLE, rule)
