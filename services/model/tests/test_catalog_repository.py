"""Kataloğun gerçek PostgreSQL'den okunması."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

import pytest
from codit_platform.db import create_engine
from sqlalchemy import insert, update
from sqlalchemy.ext.asyncio import AsyncEngine

from model_service.adapters.catalog import SqlCatalog
from model_service.adapters.tables import metadata, model_prices, models, routing_rules
from model_service.domain.pricing import LongInputPrice, TokenPrice
from model_service.seed import FAKE_MODEL_ID, STARTED_AT, SYSTEM_USER_ID, seed

pytestmark = pytest.mark.anyio
LATER = datetime(2027, 1, 1, tzinfo=UTC)
IMAGE_ID = uuid.uuid4()


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    """Başlangıç verisi, sahte modelin ikinci bir fiyatı ve birim fiyatlı bir görsel modeli."""
    engine = create_engine(empty_database_url)
    price = {"id": uuid.uuid4(), "valid_from": LATER, "created_by": SYSTEM_USER_ID}
    image = {
        "id": IMAGE_ID,
        "code": "flux",
        "display_name": "Flux",
        "provider": "fal",
        "gateway": "fal",
        "gateway_model_name": "flux",
        "kind": "image",
        "capabilities": [],
        "status": "test",
    }
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
        await connection.run_sync(seed)
        await connection.execute(
            insert(model_prices).values(
                **price,
                model_id=FAKE_MODEL_ID,
                input_per_mtok=1,
                output_per_mtok=2,
                cache_read_per_mtok=3,
                cache_write_per_mtok=4,
                long_above_tokens=5,
                long_input_per_mtok=6,
                long_output_per_mtok=7,
                long_cache_read_per_mtok=8,
                long_cache_write_per_mtok=9,
                web_search_per_call=10,
            )
        )
        await connection.execute(insert(models).values(image))
        await connection.execute(
            insert(model_prices).values(
                **price | {"id": uuid.uuid4()}, model_id=IMAGE_ID, unit="image", unit_price=5
            )
        )
    yield engine
    await engine.dispose()


async def test_model_butun_token_fiyatlariyla_okunur(engine: AsyncEngine) -> None:
    model = await SqlCatalog(engine).model(FAKE_MODEL_ID)

    assert model is not None
    assert (model.kind, model.status) == ("text", "active")
    assert model.gateway_model_name == "fake-chat"
    assert (model.context_window, model.max_output_tokens) == (128_000, 4_096)
    assert model.reasoning_effort is None
    assert set(model.prices) == {
        TokenPrice(300_000_000, 1_500_000_000, None, None, STARTED_AT),
        TokenPrice(1, 2, 3, 4, LATER, LongInputPrice(5, 6, 7, 8, 9), 10),
    }


async def test_model_dusunme_ayariyla_okunur(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            update(models).where(models.c.id == FAKE_MODEL_ID).values(reasoning_effort="low")
        )

    model = await SqlCatalog(engine).model(FAKE_MODEL_ID)

    assert model is not None
    assert model.reasoning_effort == "low"


async def test_gorsel_okuma_yetenegi_katalogdan_gelir(engine: AsyncEngine) -> None:
    before = await SqlCatalog(engine).model(FAKE_MODEL_ID)
    async with engine.begin() as connection:
        await connection.execute(
            update(models).where(models.c.id == FAKE_MODEL_ID).values(capabilities=["vision"])
        )

    after = await SqlCatalog(engine).model(FAKE_MODEL_ID)

    assert before is not None
    assert after is not None
    assert (before.has_vision, after.has_vision) == (False, True)


async def test_gorsel_modelinin_token_fiyati_yoktur(engine: AsyncEngine) -> None:
    model = await SqlCatalog(engine).model(IMAGE_ID)

    assert model is not None
    assert (model.kind, model.status, model.prices) == ("image", "test", ())


async def test_katalogda_olmayan_model_bulunamaz(engine: AsyncEngine) -> None:
    assert await SqlCatalog(engine).model(uuid.uuid4()) is None


async def test_kural_yedegi_olmadan_okunur(engine: AsyncEngine) -> None:
    catalog = SqlCatalog(engine)

    rule = await catalog.rule("default")

    assert rule is not None
    assert rule.primary == await catalog.model(FAKE_MODEL_ID)
    assert rule.fallback is None


async def test_kural_yedegiyle_okunur(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.execute(update(routing_rules).values(fallback_model_id=IMAGE_ID))

    rule = await SqlCatalog(engine).rule("trial")

    assert rule is not None
    assert rule.fallback is not None
    assert (rule.primary.id, rule.fallback.id) == (FAKE_MODEL_ID, IMAGE_ID)


async def test_yazilmamis_kural_bulunamaz(engine: AsyncEngine) -> None:
    assert await SqlCatalog(engine).rule("coding") is None
