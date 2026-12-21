"""Yarıda kalmış işlerin kapatılması, gerçek PostgreSQL'de (adapters/sql_stale_jobs.py)."""

import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import pytest
from codit_platform.db import create_engine
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.sql_jobs import SqlJobs
from media_jobs_service.adapters.sql_stale_jobs import SqlStaleJobs
from media_jobs_service.adapters.tables import media_jobs, metadata, outbox
from media_jobs_service.domain.job import JobRequest, PriceCopy
from media_jobs_service.ports.jobs import Opened
from media_jobs_service.ports.media_costs import MediaCost
from media_jobs_service.ports.stale_jobs import InterruptedJob

if TYPE_CHECKING:
    from conftest import SchemaErrors

pytestmark = pytest.mark.anyio

PRICE = PriceCopy("token", 500_000_000, 3_000_000_000, None, None, 1056, 90, 3_213_000, 3_000_000)
COST = MediaCost(uuid.uuid4(), "gorsel-model", "1024x1024", 1024, 1024, PRICE)
TWO_MINUTES = timedelta(minutes=2)
SIX_MINUTES = timedelta(minutes=6)


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
def stale(engine: AsyncEngine) -> SqlStaleJobs:
    return SqlStaleJobs(engine)


async def _job(engine: AsyncEngine, status: str, *, age: str, **values: Any) -> uuid.UUID:
    """status durumunda, age kadar önce açılmış (running ise başlamış) bir iş."""
    request = JobRequest(
        message_id=uuid.uuid4(),
        conversation_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        model_id=None,
        kind="image",
        options={"aspect": "square", "quality": "low"},
        prompt_bytes=40,
    )
    opened = await SqlJobs(engine).open_reserving(request, COST, 300)
    assert isinstance(opened, Opened)
    ago = func.now() - text(f"interval '{age}'")
    changes: dict[str, Any] = {"status": status, "created_at": ago} | values
    if status != "reserving":
        changes["reservation_id"] = uuid.uuid4()
    if status == "running":
        changes |= {"started_at": ago, "file_id": uuid.uuid4()}
    async with engine.begin() as connection:
        await connection.execute(
            update(media_jobs).where(media_jobs.c.id == opened.job.id).values(changes)
        )
    return opened.job.id


async def _row(engine: AsyncEngine, job_id: uuid.UUID) -> Any:
    async with engine.connect() as connection:
        return (await connection.execute(select(media_jobs).where(media_jobs.c.id == job_id))).one()


async def _events(engine: AsyncEngine) -> list[Any]:
    # Olayların kimliği rastgele (uuid4), aynı transaction'da created_at de aynı. Sıra yok.
    async with engine.connect() as connection:
        return list((await connection.execute(select(outbox))).all())


async def test_baslamamis_eski_isler_not_started_ile_kapanir(
    engine: AsyncEngine, stale: SqlStaleJobs, event_schema_errors: "SchemaErrors"
) -> None:
    reserving = await _job(engine, "reserving", age="3 minutes")
    reserved = await _job(engine, "reserved", age="5 minutes")
    young = await _job(engine, "reserved", age="1 minute")
    running = await _job(engine, "running", age="3 minutes")

    closed = await stale.close_unstarted(older_than=TWO_MINUTES, limit=50)

    # Önce açılan önce kapanır.
    assert closed == [reserved, reserving]
    for job_id in closed:
        row = await _row(engine, job_id)
        assert (row.status, row.error_code, row.cost, row.platform_cost) == (
            "failed",
            "not_started",
            0,
            0,
        )
        assert row.finished_at is not None
    assert (await _row(engine, young)).status == "reserved"
    assert (await _row(engine, running)).status == "running"
    events = await _events(engine)
    assert sorted(event.payload["job_id"] for event in events) == sorted(
        [str(reserved), str(reserving)]
    )
    for event in events:
        assert event.event_type == "media.failed"
        assert event.payload["error_code"] == "not_started"
        assert event_schema_errors("media.failed", event.payload) == []


async def test_yarida_kalan_is_interrupted_ile_kapanir_ve_nesnesi_doner(
    engine: AsyncEngine, stale: SqlStaleJobs, event_schema_errors: "SchemaErrors"
) -> None:
    old = await _job(engine, "running", age="7 minutes")
    young = await _job(engine, "running", age="5 minutes")
    row = await _row(engine, old)

    closed = await stale.close_interrupted(older_than=SIX_MINUTES, limit=50)

    assert closed == [InterruptedJob(old, f"{row.workspace_id}/{row.file_id}")]
    after = await _row(engine, old)
    # Sağlayıcı ücret almış olabilir: kullanıcıdan alınmaz, platformun kaybı tipik tutardır.
    assert (after.status, after.error_code, after.cost, after.platform_cost) == (
        "failed",
        "interrupted",
        0,
        PRICE.typical_cost,
    )
    assert after.cost_notes == ["cost_unknown"]
    assert (after.input_tokens, after.output_tokens) == (None, None)
    assert (await _row(engine, young)).status == "running"
    [event] = await _events(engine)
    assert event.payload["error_code"] == "interrupted"
    # Başlangıçtan kapanışa kadar geçen süre, ~7 dakika.
    assert 419_000 <= event.payload["latency_ms"] <= 425_000
    assert event_schema_errors("media.failed", event.payload) == []


async def test_baska_transaction_in_kilitledigi_is_atlanir(
    engine: AsyncEngine, stale: SqlStaleJobs
) -> None:
    locked = await _job(engine, "reserved", age="3 minutes")
    free = await _job(engine, "reserved", age="4 minutes")

    async with engine.begin() as connection:
        # createJob ya da cancelJob o anda bu satırı yazıyor.
        await connection.execute(
            select(media_jobs.c.id).where(media_jobs.c.id == locked).with_for_update()
        )
        closed = await stale.close_unstarted(older_than=TWO_MINUTES, limit=50)

    assert closed == [free]
    assert (await _row(engine, locked)).status == "reserved"


async def test_bir_turda_en_fazla_limit_kadar_is_kapanir(
    engine: AsyncEngine, stale: SqlStaleJobs
) -> None:
    for _ in range(3):
        await _job(engine, "reserved", age="3 minutes")

    assert len(await stale.close_unstarted(older_than=TWO_MINUTES, limit=2)) == 2
    assert len(await stale.close_unstarted(older_than=TWO_MINUTES, limit=2)) == 1
    assert await stale.close_unstarted(older_than=TWO_MINUTES, limit=2) == []
