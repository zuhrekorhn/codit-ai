"""İki yılı dolan ham kullanım kayıtlarının silinmesi, gerçek PostgreSQL'de."""

import asyncio
import logging
import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from codit_platform.cleanup import clean_up
from codit_platform.consumer import process_event
from sqlalchemy import Row, Table, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from usage_service.adapters.cleanup import cleanup_steps
from usage_service.adapters.tables import processed_events, usage_daily, usage_records
from usage_service.worker import HANDLERS

pytestmark = pytest.mark.anyio

# İçinde artık yıl olan iki yıl.
TWO_YEARS = timedelta(days=731)


async def _rows(engine: AsyncEngine, table: Table) -> list[Row[Any]]:
    async with engine.connect() as connection:
        return list((await connection.execute(select(table).order_by(table.c.id))).all())


async def test_iki_yili_dolan_kayit_silinir_ozeti_kalir(
    engine: AsyncEngine, make_event: Callable[..., bytes], caplog: pytest.LogCaptureFixture
) -> None:
    ages = {
        uuid.uuid4(): TWO_YEARS + timedelta(minutes=1),
        uuid.uuid4(): TWO_YEARS - timedelta(minutes=1),
    }
    for message_id, age in ages.items():
        event = make_event("message.completed.v1/valid-member-auto", message_id=str(message_id))
        await process_event(engine, processed_events, event, {}, HANDLERS)
        async with engine.begin() as connection:
            await connection.execute(
                update(usage_records)
                .where(usage_records.c.ref_id == message_id)
                .values(occurred_at=func.now() - age)
            )
    before = await _rows(engine, usage_daily)
    assert before

    with caplog.at_level(logging.INFO, logger="codit_platform.cleanup"):
        async with asyncio.timeout(10):
            assert await clean_up(cleanup_steps(engine), asyncio.Event())

    _, young = ages
    assert [row.ref_id for row in await _rows(engine, usage_records)] == [young]
    assert await _rows(engine, usage_daily) == before
    (deleted,) = [record for record in caplog.records if record.message == "cleanup.deleted"]
    assert (deleted.__dict__["step"], deleted.__dict__["count"]) == ("tbl_usage_records", 1)
