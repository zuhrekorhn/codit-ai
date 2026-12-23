"""tbl_spendings'e model'in kendi isteklerini kabul ettir

Revision ID: 5a1c8e3f7b20
Revises: 9b3e5d71c0a4
Create Date: 2026-12-23 15:00:00.000000+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "5a1c8e3f7b20"
down_revision: str | Sequence[str] | None = "9b3e5d71c0a4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "tbl_spendings"
OWNERS = "num_nonnulls(workspace_id, trial_session_id)"
TRACE = f"(status = 'cancelled' AND {OWNERS} = 0)"


def _replace(**rules: str) -> None:
    for name, rule in rules.items():
        full = op.f(f"ck_{TABLE}_{name}")
        op.drop_constraint(full, TABLE, type_="check")
        op.create_check_constraint(full, TABLE, rule)


def upgrade() -> None:
    _replace(
        source="source IN ('chat', 'media', 'model')",
        owner=f"{OWNERS} = 1 OR source = 'model' OR {TRACE}",
        kind_source="CASE source WHEN 'media' THEN kind IS NOT NULL OR status = 'cancelled'"
        " ELSE kind IS NULL END",
    )
    op.create_check_constraint(
        op.f(f"ck_{TABLE}_model"),
        TABLE,
        f"source <> 'model' OR (status = 'reported' AND NOT is_free AND {OWNERS} = 0)",
    )


def downgrade() -> None:
    # Eski kurallar bu satırları kabul etmez. Günün sayacı değişmez, defter kontrolü bu günler
    # 7 gün geçene kadar fark bildirir.
    op.execute("DELETE FROM tbl_spendings WHERE source = 'model'")
    op.drop_constraint(op.f(f"ck_{TABLE}_model"), TABLE, type_="check")
    _replace(
        source="source IN ('chat', 'media')",
        owner=f"{OWNERS} = 1 OR {TRACE}",
        kind_source="CASE source WHEN 'chat' THEN kind IS NULL"
        " ELSE kind IS NOT NULL OR status = 'cancelled' END",
    )
