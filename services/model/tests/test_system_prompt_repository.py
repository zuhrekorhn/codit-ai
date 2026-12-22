"""Yayındaki sistem promptunun gerçek PostgreSQL'den okunması."""

import asyncio
import hashlib
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from codit_platform.db import create_engine
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from model_service.adapters.system_prompts import SqlLivePrompt
from model_service.adapters.tables import metadata, system_prompt_publications, system_prompts
from model_service.domain.system_prompt import SYSTEM_PROMPT, SystemPrompt

pytestmark = pytest.mark.anyio
PYPROJECT = Path(__file__).parents[1] / "pyproject.toml"


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    """Tabloları açık, içi boş veritabanı."""
    sync = create_sync_engine(empty_database_url)
    metadata.create_all(sync)
    sync.dispose()
    engine = create_engine(empty_database_url)
    yield engine
    await engine.dispose()


async def test_migration_bugunku_metni_v1_olarak_yayina_alir(
    monkeypatch: pytest.MonkeyPatch, empty_database_url: str
) -> None:
    monkeypatch.setenv("MODEL_DATABASE_URL", empty_database_url)
    await asyncio.to_thread(command.upgrade, Config(toml_file=PYPROJECT), "head")
    engine = create_engine(empty_database_url)

    live = await SqlLivePrompt(engine).live()
    await engine.dispose()

    assert live == SystemPrompt("v1", SYSTEM_PROMPT.text)
    # Kodda duran metnin özeti. Migration'daki kopya bayt bayt aynı olmalı.
    digest = hashlib.sha256(SYSTEM_PROMPT.text.encode()).hexdigest()
    assert digest[:16] == "c72fd026e4f3cd34"


async def test_hic_yayin_yoksa_bos_doner(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.execute(insert(system_prompts).values(version=1, text="a", note="n"))

    assert await SqlLivePrompt(engine).live() is None


async def test_yayindaki_surum_en_son_eklenen_yayin_satiridir(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            insert(system_prompts),
            [
                {"version": 1, "text": "Bir", "search_text": "Ara", "note": "n"},
                {"version": 2, "text": "İki", "search_text": None, "note": "n"},
            ],
        )
        # v2 yayına girdi, sonra v1'e geri dönüldü.
        await connection.execute(
            insert(system_prompt_publications), [{"version": 1}, {"version": 2}, {"version": 1}]
        )

    assert await SqlLivePrompt(engine).live() == SystemPrompt("v1", "Bir", "Ara")
