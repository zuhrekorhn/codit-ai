"""GET /status ucu, gerçek PostgreSQL ve Redis ile."""

import asyncio
import logging
from collections.abc import AsyncIterator
from typing import Any

import pytest
from codit_platform.db import NAMING_CONVENTION, create_engine
from codit_platform.outbox import outbox_table, write_event
from codit_platform.status import status_router
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient, Response
from sqlalchemy import MetaData, Table, func, text, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

pytestmark = pytest.mark.anyio

# 1 numaralı portu kimse dinlemez, bağlantı hemen reddedilir.
CLOSED_DATABASE = "postgresql+psycopg://kisi:gizli@127.0.0.1:1/yok"
CLOSED_REDIS = "redis://:gizli@127.0.0.1:1"

metadata = MetaData(naming_convention=NAMING_CONVENTION)
outbox = outbox_table(metadata)


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    yield engine
    await engine.dispose()


async def _ask(
    engine: AsyncEngine, *, redis_url: str | None = None, table: Table | None = None
) -> Response:
    app = FastAPI()
    app.include_router(status_router(engine, redis_url=redis_url, outbox=table))
    async with AsyncClient(transport=ASGITransport(app), base_url="http://servis") as client:
        return await client.get("/status")


async def test_giden_kutusunda_bekleyenleri_ve_bilerek_bekletilenleri_ayri_sayar(
    engine: AsyncEngine, redis_url: str
) -> None:
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    async with AsyncSession(engine) as session, session.begin():
        for wait in ("-10 minutes", "1 hour"):
            event_id = await write_event(
                session, outbox, event_type="user.registered", event_version=1, payload={}
            )
            await session.execute(
                update(outbox)
                .where(outbox.c.id == event_id)
                .values(next_attempt_at=func.now() + text(f"interval '{wait}'"))
            )

    body = (await _ask(engine, redis_url=redis_url, table=outbox)).json()

    delay = body["outbox"].pop("oldest_delay_seconds")
    assert body == {
        "database": "ok",
        "redis": "ok",
        "publishes_events": True,
        "outbox": {"waiting": 1, "held": 1},
    }
    assert 600 <= delay < 660


async def test_kutusu_ve_redisi_olmayan_servis_bunlari_bos_birakir(engine: AsyncEngine) -> None:
    assert (await _ask(engine)).json() == {
        "database": "ok",
        "redis": None,
        "publishes_events": False,
        "outbox": None,
    }


async def test_okunamayan_kutu_sifir_gorunmez(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    # Tablo açılmadı, bu yüzden sorgu hata verir ama veritabanı ayaktadır.
    with caplog.at_level(logging.WARNING):
        body = (await _ask(engine, table=outbox)).json()

    assert (body["database"], body["publishes_events"], body["outbox"]) == ("ok", True, None)
    assert "status.outbox_unreadable" in caplog.messages


async def test_parcalar_kapaliyken_de_200_doner_ve_adres_yazmaz() -> None:
    engine = create_engine(CLOSED_DATABASE)

    response = await _ask(engine, redis_url=CLOSED_REDIS, table=outbox)
    await engine.dispose()

    assert response.status_code == 200
    assert response.json() == {
        "database": "unreachable",
        "redis": "unreachable",
        "publishes_events": True,
        "outbox": None,
    }
    assert "gizli" not in response.text
    assert "127.0.0.1" not in response.text
