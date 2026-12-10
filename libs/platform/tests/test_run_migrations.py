from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

ENV_PY = """
from alembic import context
from sqlalchemy import MetaData

from codit_platform.migrations import run_migrations

run_migrations(MetaData(), context.config.attributes["url"])
"""

FIRST_MIGRATION = """
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("tbl_examples", sa.Column("id", sa.Integer, primary_key=True))


def downgrade() -> None:
    op.drop_table("tbl_examples")
"""


def _alembic_config(tmp_path: Path, url: str) -> Config:
    (tmp_path / "versions").mkdir()
    (tmp_path / "env.py").write_text(ENV_PY, encoding="utf-8")
    (tmp_path / "versions" / "0001_first.py").write_text(FIRST_MIGRATION, encoding="utf-8")
    config = Config()
    config.set_main_option("script_location", str(tmp_path))
    config.attributes["url"] = url
    return config


def _tables(url: str) -> set[str]:
    engine = create_engine(url)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_migration_tabloyu_acar_ve_surumu_kaydeder(tmp_path: Path, empty_database_url: str) -> None:
    config = _alembic_config(tmp_path, empty_database_url)

    command.upgrade(config, "head")

    assert _tables(empty_database_url) == {"tbl_examples", "alembic_version"}


def test_migration_ikinci_kez_calisinca_bir_sey_degistirmez(
    tmp_path: Path, empty_database_url: str
) -> None:
    config = _alembic_config(tmp_path, empty_database_url)
    command.upgrade(config, "head")

    command.upgrade(config, "head")

    assert _tables(empty_database_url) == {"tbl_examples", "alembic_version"}
