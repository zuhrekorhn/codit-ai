"""İş satırlarının saklanması, gerçek PostgreSQL'de."""

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest
from codit_platform.db import create_engine
from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.sql_jobs import SqlJobs, lock_message
from media_jobs_service.adapters.tables import job_cancellations, media_files, media_jobs, metadata
from media_jobs_service.domain.job import JobRequest, PriceCopy
from media_jobs_service.ports.jobs import Cancelled, Opened
from media_jobs_service.ports.media_costs import MediaCost
from media_jobs_service.ports.unavailable import UnavailableError

pytestmark = pytest.mark.anyio

PRICE = PriceCopy("token", 500_000_000, 3_000_000_000, None, None, 1056, 90, 3_213_000, 3_213_000)
COST = MediaCost(uuid.uuid4(), "gorsel-model", "1024x1024", 1024, 1024, PRICE)


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
def jobs(engine: AsyncEngine) -> SqlJobs:
    return SqlJobs(engine)


def _request(**changes: Any) -> JobRequest:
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
    return replace(request, **changes)


async def _open(jobs: SqlJobs, request: JobRequest | None = None) -> Opened:
    opened = await jobs.open_reserving(request or _request(), COST, 300)
    assert isinstance(opened, Opened)
    return opened


async def _set(engine: AsyncEngine, job_id: uuid.UUID, **values: Any) -> None:
    async with engine.begin() as connection:
        await connection.execute(update(media_jobs).where(media_jobs.c.id == job_id).values(values))


async def test_acilan_is_istegin_ve_fiyatin_kopyasini_tasir(jobs: SqlJobs) -> None:
    request = _request(model_id=uuid.uuid4())

    opened = await _open(jobs, request)

    job = opened.job
    assert opened.created
    assert job.status == "reserving"
    assert request.matches(job)
    assert (job.model_id, job.gateway_model_name, job.size) == (
        COST.model_id,
        "gorsel-model",
        "1024x1024",
    )
    assert job.price == PRICE
    assert job.max_duration_seconds == 300
    assert (job.reservation_id, job.file_id, job.cost, job.started_at) == (None, None, None, None)
    assert await jobs.find(request.message_id) == job


async def test_ayni_mesajla_ikinci_is_acilmaz(jobs: SqlJobs, engine: AsyncEngine) -> None:
    request = _request()
    first = await _open(jobs, request)

    second = await _open(jobs, _request(message_id=request.message_id, prompt_bytes=99))

    assert second == Opened(first.job, created=False)
    async with engine.connect() as connection:
        assert await connection.scalar(select(func.count()).select_from(media_jobs)) == 1


async def test_ayni_anda_gelen_iki_istekten_biri_satir_yazar(jobs: SqlJobs) -> None:
    request = _request()

    results = await asyncio.gather(*(jobs.open_reserving(request, COST, 300) for _ in range(5)))

    assert sorted(isinstance(r, Opened) and r.created for r in results) == [False] * 4 + [True]
    assert len({r.job.id for r in results if isinstance(r, Opened)}) == 1


async def test_iptal_izi_varsa_is_acilmaz(jobs: SqlJobs, engine: AsyncEngine) -> None:
    request = _request()
    async with engine.begin() as connection:
        await connection.execute(insert(job_cancellations).values(message_id=request.message_id))

    assert isinstance(await jobs.open_reserving(request, COST, 300), Cancelled)
    assert isinstance(await jobs.find(request.message_id), Cancelled)


async def test_olmayan_is_bulunmaz(jobs: SqlJobs) -> None:
    assert await jobs.find(uuid.uuid4()) is None


async def test_rezervi_gelen_is_reserved_olur(jobs: SqlJobs) -> None:
    job = (await _open(jobs)).job
    reservation = uuid.uuid4()

    reserved = await jobs.mark_reserved(job.id, reservation)

    assert reserved is not None
    assert (reserved.status, reserved.reservation_id) == ("reserved", reservation)
    # Durum yalnızca ileri gider. İkinci yazma bir şey değiştirmez.
    assert await jobs.mark_reserved(job.id, uuid.uuid4()) is None
    assert await jobs.find(job.message_id) == reserved


async def test_kapanmis_is_reserved_olmaz(jobs: SqlJobs, engine: AsyncEngine) -> None:
    job = (await _open(jobs)).job
    await _set(
        engine,
        job.id,
        status="failed",
        error_code="not_started",
        cost=0,
        platform_cost=0,
        finished_at=func.now(),
    )

    assert await jobs.mark_reserved(job.id, uuid.uuid4()) is None


async def test_reserved_is_baslangic_zamani_ve_dosya_kimligiyle_running_olur(
    jobs: SqlJobs,
) -> None:
    job = (await _open(jobs)).job
    reserved = await jobs.mark_reserved(job.id, uuid.uuid4())
    assert reserved is not None

    running = await jobs.mark_running(job.id)

    assert running is not None
    assert running.status == "running"
    assert running.started_at is not None
    assert running.file_id is not None
    # Dosyanın kimliği zamana göre sıralı (uuidv7).
    assert running.file_id.version == 7
    # İkinci başlatma bir şey değiştirmez, ikinci bir dosya kimliği de çıkmaz.
    assert await jobs.mark_running(job.id) is None
    assert await jobs.find(job.message_id) == running


async def test_rezervi_gelmemis_ya_da_kapanmis_is_baslamaz(
    jobs: SqlJobs, engine: AsyncEngine
) -> None:
    reserving = (await _open(jobs)).job
    closed = (await _open(jobs)).job
    await _set(
        engine,
        closed.id,
        status="failed",
        error_code="not_started",
        cost=0,
        platform_cost=0,
        finished_at=func.now(),
    )

    assert await jobs.mark_running(reserving.id) is None
    assert await jobs.mark_running(closed.id) is None


async def test_yalnizca_reserving_is_silinir(jobs: SqlJobs) -> None:
    waiting, held = (await _open(jobs)).job, (await _open(jobs)).job
    await jobs.mark_reserved(held.id, uuid.uuid4())

    await jobs.delete_reserving(waiting.id)
    await jobs.delete_reserving(held.id)

    assert await jobs.find(waiting.message_id) is None
    found = await jobs.find(held.message_id)
    assert found is not None
    assert not isinstance(found, Cancelled)
    assert found.status == "reserved"


async def test_kilitli_okuma_kimlikle_yapilir(jobs: SqlJobs) -> None:
    request = _request()
    old = (await _open(jobs, request)).job
    await jobs.delete_reserving(old.id)
    # Aynı message_id ile sonradan açılan iş eskisinin yerine geçmez.
    new = (await _open(jobs, request)).job

    assert await jobs.read_locked(old.id, request.message_id) is None
    assert await jobs.read_locked(new.id, request.message_id) == new


async def test_acik_isler_sayilir(jobs: SqlJobs, engine: AsyncEngine) -> None:
    _reserving, reserved, running, done = [(await _open(jobs)).job for _ in range(4)]
    for job in (reserved, running, done):
        await jobs.mark_reserved(job.id, uuid.uuid4())
    for job in (running, done):
        await _set(engine, job.id, status="running", started_at=func.now(), file_id=uuid.uuid4())
    await _set(engine, done.id, status="completed", finished_at=func.now(), cost=1, platform_cost=0)

    assert await jobs.count_open() == 3


async def test_isin_silinmemis_dosyalari(jobs: SqlJobs, engine: AsyncEngine) -> None:
    job = (await _open(jobs)).job
    kept, deleted = uuid.uuid4(), uuid.uuid4()
    async with engine.begin() as connection:
        for file_id in (kept, deleted):
            await connection.execute(
                insert(media_files).values(
                    id=file_id,
                    job_id=job.id,
                    workspace_id=job.workspace_id,
                    conversation_id=job.conversation_id,
                    origin="generated",
                    object_key=f"{job.workspace_id}/{file_id}",
                    content_type="image/png",
                    size_bytes=100,
                    width=1024,
                    height=1024,
                    key_encrypted=None if file_id == deleted else b"k" * 61,
                    master_key_id=None if file_id == deleted else "mk1",
                    deleted_at=datetime.now(UTC) if file_id == deleted else None,
                )
            )

    assert await jobs.file_ids(job.id) == [kept]
    assert await jobs.file_ids(uuid.uuid4()) == []


async def test_kilit_beklenirken_sure_dolarsa_cevapsiz_sayilir(
    jobs: SqlJobs, engine: AsyncEngine, caplog: pytest.LogCaptureFixture
) -> None:
    request = _request()
    held, release = asyncio.Event(), asyncio.Event()

    async def hold() -> None:
        async with engine.begin() as connection:
            await lock_message(connection, request.message_id)
            held.set()
            await release.wait()

    holder = asyncio.create_task(hold())
    await held.wait()
    started = time.monotonic()
    try:
        with caplog.at_level(logging.WARNING), pytest.raises(UnavailableError):
            await jobs.open_reserving(request, COST, 300)
    finally:
        release.set()
        await holder

    assert 1.5 < time.monotonic() - started < 4
    assert [(r.getMessage(), getattr(r, "sqlstate", None)) for r in caplog.records] == [
        ("db.unavailable", "55P03")
    ]
    assert await jobs.find(request.message_id) is None


async def test_havuzda_baglanti_yoksa_cevapsiz_sayilir(
    empty_database_url: str, caplog: pytest.LogCaptureFixture
) -> None:
    engine = create_engine(empty_database_url, max_connections=1, pool_timeout=0.2)
    try:
        async with engine.connect():
            with caplog.at_level(logging.WARNING), pytest.raises(UnavailableError):
                await SqlJobs(engine).find(uuid.uuid4())
    finally:
        await engine.dispose()

    assert [r.getMessage() for r in caplog.records] == ["db.pool_exhausted"]
