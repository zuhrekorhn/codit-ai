from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"


def test_migrationlar_tablo_tanimlariyla_uyusur(
    monkeypatch: pytest.MonkeyPatch, empty_database_url: str
) -> None:
    """Boş veritabanına bütün migration'lar uygulanınca veritabanı tables.py ile aynı olmalı.

    Bir tablo tables.py'ye eklenip migration'ı yazılmazsa command.check hata verir.
    """
    monkeypatch.setenv("CHAT_DATABASE_URL", empty_database_url)
    config = Config(toml_file=PYPROJECT)

    command.upgrade(config, "head")

    command.check(config)
