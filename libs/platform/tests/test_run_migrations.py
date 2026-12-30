from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, make_url, text

ENV_PY = """
from alembic import context
from sqlalchemy import MetaData

from codit_platform.migrations import run_migrations

run_migrations(MetaData(), context.config.attributes["url"], app_role="ornek_app")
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


def test_yonetici_kullanici_yoksa_uyarip_devam_eder(
    tmp_path: Path, empty_database_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    config = _alembic_config(tmp_path, empty_database_url)
    config.attributes["app_role"] = "acilmamis_app"

    command.upgrade(config, "head")

    assert _tables(empty_database_url) == {"tbl_examples", "alembic_version"}
    assert "acilmamis_app" in caplog.text


def test_tablolarin_sahibi_kullanici_yoksa_durur(
    tmp_path: Path, empty_database_url: str, app_role: str
) -> None:
    """Servis o kullanıcıyla bağlanacak. migrate geçseydi hata ancak servis açılınca görünürdü."""
    engine = create_engine(empty_database_url)
    with engine.begin() as connection:
        connection.execute(text(f"GRANT CREATE ON SCHEMA public TO {app_role}"))
    engine.dispose()
    # Yönetici olmayan bir kullanıcı yeter, compose'da migrate de böyle bağlanır.
    owner = make_url(empty_database_url).update_query_dict({"options": f"-c role={app_role}"})
    config = _alembic_config(tmp_path, owner.render_as_string(hide_password=False))
    config.attributes["app_role"] = "acilmamis_app"

    with pytest.raises(RuntimeError, match=r"acilmamis_app.*02-app-roles\.sh"):
        command.upgrade(config, "head")


def test_sonradan_acilan_kullanici_eski_tablolarda_da_yetki_alir(
    tmp_path: Path, empty_database_url: str, app_role: str
) -> None:
    """Dolu bir veritabanında uygulanacak yeni migration olmaz, izinler yine de verilmeli."""
    config = _alembic_config(tmp_path, empty_database_url)
    config.attributes["app_role"] = "acilmamis_app"
    command.upgrade(config, "head")

    config.attributes["app_role"] = app_role
    command.upgrade(config, "head")

    engine = create_engine(empty_database_url)
    with engine.connect() as connection:
        query = text("SELECT has_table_privilege(:role, 'tbl_examples', 'INSERT')")
        assert connection.scalar(query, {"role": app_role}) is True
    engine.dispose()
