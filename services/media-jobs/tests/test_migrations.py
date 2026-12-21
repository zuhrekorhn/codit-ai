from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"


def test_migrationlar_geri_alinip_yeniden_uygulanir_ve_tablo_tanimlariyla_uyusur(
    monkeypatch: pytest.MonkeyPatch, empty_database_url: str
) -> None:
    """Migration'lar boş veritabanına uygulanır, geri alınır ve yeniden uygulanır.

    Bir migration'ın downgrade'i hata verirse ya da geride bir şey bırakırsa tur düşer.
    Turdan sonra veritabanı tables.py ile aynı olmalı. Bir tablo tables.py'ye eklenip
    migration'ı yazılmazsa command.check hata verir.
    """
    monkeypatch.setenv("MEDIA_JOBS_DATABASE_URL", empty_database_url)
    config = Config(toml_file=PYPROJECT)

    command.upgrade(config, "head")
    command.downgrade(config, "base")
    command.upgrade(config, "head")

    command.check(config)
