"""Silinecek dosyaların satırları, gerçek PostgreSQL'de (adapters/sql_file_deletions.py)."""

import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from codit_platform.db import create_engine
from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from media_jobs_service.adapters.sql_file_deletions import SqlFileDeletions, mark_files
from media_jobs_service.adapters.sql_jobs import SqlJobs
from media_jobs_service.adapters.tables import media_files, media_jobs, metadata
from media_jobs_service.domain.job import JobRequest, PriceCopy
from media_jobs_service.ports.file_deletions import MarkedFile
from media_jobs_service.ports.jobs import Opened
from media_jobs_service.ports.media_costs import MediaCost

pytestmark = pytest.mark.anyio

PRICE = PriceCopy("token", 500_000_000, 3_000_000_000, None, None, 1056, 90, 3_213_000, 3_000_000)
COST = MediaCost(uuid.uuid4(), "gorsel-model", "1024x1024", 1024, 1024, PRICE)
WORKSPACE = uuid.uuid4()


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield engine
    await engine.dispose()


async def _job(engine: AsyncEngine, status: str = "completed") -> uuid.UUID:
    request = JobRequest(
        message_id=uuid.uuid4(),
        conversation_id=uuid.uuid4(),
        workspace_id=WORKSPACE,
        user_id=uuid.uuid4(),
        model_id=None,
        kind="image",
        options={"aspect": "square", "quality": "low"},
        prompt_bytes=40,
    )
    opened = await SqlJobs(engine).open_reserving(request, COST, 300)
    assert isinstance(opened, Opened)
    changes: dict[str, Any] = {"status": status, "reservation_id": uuid.uuid4()}
    if status in ("running", "completed"):
        changes |= {"started_at": func.now(), "file_id": uuid.uuid4()}
    if status == "completed":
        changes |= {"finished_at": func.now(), "cost": 833_000, "platform_cost": 0}
    async with engine.begin() as connection:
        await connection.execute(
            update(media_jobs).where(media_jobs.c.id == opened.job.id).values(changes)
        )
    return opened.job.id


async def _file(engine: AsyncEngine, job_id: uuid.UUID) -> uuid.UUID:
    file_id = uuid.uuid4()
    async with engine.begin() as connection:
        conversation_id = await connection.scalar(
            select(media_jobs.c.conversation_id).where(media_jobs.c.id == job_id)
        )
        await connection.execute(
            insert(media_files).values(
                id=file_id,
                job_id=job_id,
                workspace_id=WORKSPACE,
                conversation_id=conversation_id,
                origin="generated",
                object_key=f"{WORKSPACE}/{file_id}",
                content_type="image/png",
                size_bytes=100,
                width=1024,
                height=1024,
                key_encrypted=b"anahtar",
                master_key_id="k1",
            )
        )
    return file_id


async def _mark(engine: AsyncEngine, *file_ids: uuid.UUID) -> int:
    async with AsyncSession(engine) as session, session.begin():
        return await mark_files(session, media_files.c.id.in_(file_ids))


async def _ids(engine: AsyncEngine, table: Any) -> set[uuid.UUID]:
    async with engine.connect() as connection:
        return set((await connection.execute(select(table.c.id))).scalars())


async def test_isaretlenen_dosyanin_anahtari_hemen_silinir(engine: AsyncEngine) -> None:
    file_id = await _file(engine, await _job(engine))

    assert await _mark(engine, file_id) == 1

    async with engine.connect() as connection:
        row = (await connection.execute(select(media_files))).one()
    assert (row.key_encrypted, row.master_key_id) == (None, None)
    assert row.deleted_at is not None
    assert await SqlFileDeletions(engine).marked_files(limit=10) == [
        MarkedFile(file_id, f"{WORKSPACE}/{file_id}")
    ]


async def test_ikinci_isaretleme_bir_sey_degistirmez(engine: AsyncEngine) -> None:
    file_id = await _file(engine, await _job(engine))
    await _mark(engine, file_id)

    assert await _mark(engine, file_id) == 0


async def test_isaretlenmeyen_dosya_silinecekler_arasinda_yok(engine: AsyncEngine) -> None:
    await _file(engine, await _job(engine))

    assert await SqlFileDeletions(engine).marked_files(limit=10) == []


async def test_son_dosyasi_silinen_biten_is_de_silinir(engine: AsyncEngine) -> None:
    job_id = await _job(engine)
    file_id = await _file(engine, job_id)
    await _mark(engine, file_id)

    await SqlFileDeletions(engine).forget(file_id)

    assert await _ids(engine, media_files) == set()
    assert await _ids(engine, media_jobs) == set()


async def test_baska_dosyasi_kalan_is_silinmez(engine: AsyncEngine) -> None:
    job_id = await _job(engine)
    first, second = await _file(engine, job_id), await _file(engine, job_id)
    await _mark(engine, first)

    await SqlFileDeletions(engine).forget(first)

    assert await _ids(engine, media_files) == {second}
    assert await _ids(engine, media_jobs) == {job_id}


async def test_isaretlenmemis_dosya_unutulmaz(engine: AsyncEngine) -> None:
    job_id = await _job(engine)
    file_id = await _file(engine, job_id)

    await SqlFileDeletions(engine).forget(file_id)

    assert await _ids(engine, media_files) == {file_id}
    assert await _ids(engine, media_jobs) == {job_id}


async def test_silinen_dosyayi_ikinci_kez_unutmak_zararsizdir(engine: AsyncEngine) -> None:
    file_id = await _file(engine, await _job(engine))
    await _mark(engine, file_id)
    deletions = SqlFileDeletions(engine)

    await deletions.forget(file_id)
    await deletions.forget(file_id)

    assert await _ids(engine, media_files) == set()
