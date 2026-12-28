"""Engel kayıtlarına eşik ekleyen migration eski satırları kaybetmiyor mu?"""

from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"


def test_eski_engele_kendi_kademesinin_esigi_yaziliyor(
    monkeypatch: pytest.MonkeyPatch, empty_database_url: str
) -> None:
    monkeypatch.setenv("MODEL_DATABASE_URL", empty_database_url)
    config = Config(toml_file=PYPROJECT)
    command.upgrade(config, "a7c5f2e81d43")
    engine = create_engine(empty_database_url)
    try:
        with engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO tbl_moderation_blocks
                        (channel, topic, level, score, provider_version, blocked_at)
                    VALUES ('text', 'hate', 'low', 0.5, 'omni', now()),
                           ('text', 'hate', 'high', 0.2, 'omni', now())
                    """
                )
            )

        command.upgrade(config, "e91b4d6a20f7")

        with engine.connect() as connection:
            rows = connection.execute(
                text("SELECT level, threshold FROM tbl_moderation_blocks ORDER BY id")
            ).all()
            source = connection.execute(
                text(
                    "SELECT measured_with FROM tbl_moderation_topics"
                    " WHERE channel = 'image_input' AND topic = 'violence'"
                )
            ).scalar_one()
    finally:
        engine.dispose()

    assert [tuple(row) for row in rows] == [("low", Decimal("0.48")), ("high", Decimal("0.19"))]
    assert source == "elle seçildi, görsel ölçülmedi"
