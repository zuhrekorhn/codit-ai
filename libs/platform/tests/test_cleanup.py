"""Eski kayıtların silinmesi, gerçek PostgreSQL ile."""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
from codit_platform import cleanup
from codit_platform.cleanup import clean_up, delete_old_rows, processed_events, sent_events
from codit_platform.consumer import processed_events_table
from codit_platform.db import create_engine
from codit_platform.outbox import outbox_table
from sqlalchemy import MetaData, func, insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

pytestmark = pytest.mark.anyio
metadata = MetaData()
OUTBOX = outbox_table(metadata)
PROCESSED = processed_events_table(metadata)


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    # psycopg'nin async hali Windows'un varsayılan olay döngüsüyle çalışmaz.
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield engine
    await engine.dispose()


async def _add_event(
    engine: AsyncEngine, *, written: timedelta, sent: timedelta | None
) -> uuid.UUID:
    """written ve sent: ne kadar önce yazıldığı ve gönderildiği."""
    event_id = uuid.uuid4()
    async with engine.begin() as connection:
        await connection.execute(
            insert(OUTBOX).values(
                id=event_id,
                event_type="message.completed",
                event_version=1,
                payload={},
                traceparent="00",
                created_at=func.now() - written,
                published_at=None if sent is None else func.now() - sent,
            )
        )
    return event_id


async def _add_processed(engine: AsyncEngine, age: timedelta) -> uuid.UUID:
    event_id = uuid.uuid4()
    async with engine.begin() as connection:
        await connection.execute(
            insert(PROCESSED).values(
                event_id=event_id, event_type="message.completed", processed_at=func.now() - age
            )
        )
    return event_id


async def _processed(engine: AsyncEngine) -> set[uuid.UUID]:
    async with engine.connect() as connection:
        return set((await connection.execute(select(PROCESSED.c.event_id))).scalars())


async def test_gonderilmis_olay_yedi_gun_sonra_silinir(engine: AsyncEngine) -> None:
    long_ago = timedelta(days=30)
    await _add_event(engine, written=long_ago, sent=timedelta(days=7, minutes=1))
    recent = await _add_event(engine, written=long_ago, sent=timedelta(days=6, hours=23))
    unsent = await _add_event(engine, written=long_ago, sent=None)

    await clean_up({"tbl_outbox": sent_events(engine, OUTBOX)}, asyncio.Event())

    async with engine.connect() as connection:
        left = set((await connection.execute(select(OUTBOX.c.id))).scalars())
    assert left == {recent, unsent}


async def test_islenmis_olay_doksan_gun_sonra_silinir(engine: AsyncEngine) -> None:
    await _add_processed(engine, timedelta(days=90, minutes=1))
    recent = await _add_processed(engine, timedelta(days=89, hours=23))

    await clean_up({"tbl_processed_events": processed_events(engine, PROCESSED)}, asyncio.Event())

    assert await _processed(engine) == {recent}


async def test_satirlar_gruplar_halinde_silinir(
    engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    for _ in range(5):
        await _add_processed(engine, timedelta(days=2))
    delete = delete_old_rows(
        engine, PROCESSED, PROCESSED.c.processed_at, timedelta(days=1), batch_size=2
    )

    assert await delete() == 2
    with caplog.at_level(logging.INFO):
        await clean_up({"tbl_processed_events": delete}, asyncio.Event())

    assert await _processed(engine) == set()
    (record,) = [r for r in caplog.records if r.message == "cleanup.deleted"]
    assert (record.__dict__["step"], record.__dict__["count"]) == ("tbl_processed_events", 3)


async def test_bir_adimin_hatasi_digerini_durdurmaz(caplog: pytest.LogCaptureFixture) -> None:
    remaining = [4, 0]

    async def broken() -> int:
        raise RuntimeError("gizli ayrıntı")

    async def working() -> int:
        return remaining.pop(0)

    await clean_up({"bozuk": broken, "saglam": working}, asyncio.Event())

    assert remaining == []
    (record,) = [r for r in caplog.records if r.message == "cleanup.failed"]
    assert (record.__dict__["step"], record.__dict__["error"]) == ("bozuk", "RuntimeError")


async def test_asili_kalan_grup_kesilir(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cleanup, "BATCH_TIMEOUT_SECONDS", 0.05)

    async def stuck() -> int:
        await asyncio.sleep(60)
        return 0

    async with asyncio.timeout(5):
        await clean_up({"asili": stuck}, asyncio.Event())


async def test_durma_istenince_yeni_gruba_baslanmaz() -> None:
    stop, calls = asyncio.Event(), 0

    async def endless() -> int:
        nonlocal calls
        calls += 1
        stop.set()
        return 1

    async with asyncio.timeout(5):
        await clean_up({"ilk": endless, "ikinci": endless}, stop)

    assert calls == 1
