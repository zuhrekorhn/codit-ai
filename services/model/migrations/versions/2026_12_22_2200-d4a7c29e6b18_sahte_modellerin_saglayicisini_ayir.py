"""Sahte modellerin sağlayıcısını ayır

Revision ID: d4a7c29e6b18
Revises: b8e4d1f36c72
Create Date: 2026-12-22 22:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op

revision: str = "d4a7c29e6b18"
down_revision: str | Sequence[str] | None = "b8e4d1f36c72"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = "provider IN ('anthropic', 'openai', 'google', 'deepseek', 'fal')"
NEW = "provider IN ('anthropic', 'openai', 'google', 'deepseek', 'fal', 'fake')"


def upgrade() -> None:
    _check(NEW)
    # LiteLLM'de yalnızca sahte modellerin adı fake- ile başlar (infra/litellm/config.yaml).
    op.execute(
        "UPDATE tbl_models SET provider = 'fake'"
        " WHERE gateway = 'litellm' AND gateway_model_name LIKE 'fake-%'"
    )


def downgrade() -> None:
    op.execute("UPDATE tbl_models SET provider = 'openai' WHERE provider = 'fake'")
    _check(OLD)


def _check(condition: str) -> None:
    name = op.f("ck_tbl_models_provider")
    op.drop_constraint(name, "tbl_models", type_="check")
    op.create_check_constraint(name, "tbl_models", condition)
