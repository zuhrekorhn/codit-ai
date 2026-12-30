"""Engellenen isteklerin kaydı (adapters/moderation_blocks.py)."""

import asyncio
from collections.abc import AsyncIterator
from typing import Any

import pytest
from codit_platform.db import create_engine as create_async_engine
from sqlalchemy import create_engine, select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from model_service.adapters.moderation_blocks import SqlModerationBlocks
from model_service.adapters.tables import metadata, moderation_blocks
from model_service.domain.moderation_decision import ModerationDecision

pytestmark = pytest.mark.anyio
BLOCKED = ModerationDecision(
    is_allowed=False,
    topic="hate",
    level="low",
    score=0.4823456,
    threshold=0.48,
    checked_topics=("hate", "sexual"),
    provider_version="omni-moderation-latest",
)


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    setup = create_engine(empty_database_url)
    metadata.create_all(setup)
    setup.dispose()
    engine = create_async_engine(empty_database_url)
    yield engine
    await engine.dispose()


async def _rows(engine: AsyncEngine) -> list[Any]:
    async with engine.connect() as connection:
        return list((await connection.execute(select(moderation_blocks))).all())


async def test_engellenen_istek_kaydediliyor(engine: AsyncEngine) -> None:
    await SqlModerationBlocks(engine).write("text", BLOCKED)

    row = (await _rows(engine))[0]

    assert (row.channel, row.topic, row.level) == ("text", "hate", "low")
    assert float(row.threshold) == 0.48
    assert row.provider_version == "omni-moderation-latest"
    assert row.blocked_at is not None


async def test_puan_uc_basamaga_yuvarlaniyor(engine: AsyncEngine) -> None:
    """Sağlayıcı uzun ondalık veriyor, sütun üç basamak tutuyor."""
    await SqlModerationBlocks(engine).write("text", BLOCKED)

    assert float((await _rows(engine))[0].score) == 0.482


async def test_kisi_ve_metin_satirda_yok(engine: AsyncEngine) -> None:
    """Satır kimseye bağlanamıyor. Konu ve puan özel nitelikli veri çıkarımına yol açabilir."""
    names = {column.name for column in moderation_blocks.columns}

    assert names == {
        "id",
        "channel",
        "topic",
        "level",
        "score",
        "threshold",
        "provider_version",
        "blocked_at",
    }


async def test_gecen_istek_kaydedilmiyor(engine: AsyncEngine) -> None:
    allowed = ModerationDecision(True, None, None, None, None, ("hate",), "omni-moderation-latest")

    await SqlModerationBlocks(engine).write("text", allowed)

    assert await _rows(engine) == []


async def test_yazma_basarisiz_olunca_hata_firlatmiyor(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    """Kaydın tutulamaması kararı değiştirmemeli, istek zaten durduruldu."""
    async with engine.begin() as connection:
        await connection.execute(text("DROP TABLE tbl_moderation_blocks"))

    with caplog.at_level("WARNING"):
        await SqlModerationBlocks(engine).write("text", BLOCKED)

    assert "moderation.block_not_saved" in caplog.text
