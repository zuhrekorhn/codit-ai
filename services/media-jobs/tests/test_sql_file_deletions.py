"""Silinecek dosyaların satırları, gerçek PostgreSQL'de (adapters/sql_file_deletions.py)."""

import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import pytest
from codit_platform.db import create_engine
from media_rows import file_row, job_row, upload_row
from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from media_jobs_service.adapters.sql_file_deletions import SqlFileDeletions, mark_files
from media_jobs_service.adapters.tables import deleted_accounts, media_files, media_jobs, metadata
from media_jobs_service.ports.file_deletions import MarkedFile

pytestmark = pytest.mark.anyio

WORKSPACE = uuid.uuid4()


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield engine
    await engine.dispose()


async def _job(engine: AsyncEngine) -> uuid.UUID:
    return await job_row(engine, WORKSPACE)


async def _file(engine: AsyncEngine, job_id: uuid.UUID) -> uuid.UUID:
    return await file_row(engine, job_id)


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


async def test_mesaja_baglanmayan_eski_yukleme_isaretlenir(engine: AsyncEngine) -> None:
    old, new = timedelta(hours=25), timedelta(hours=23)
    forgotten = await upload_row(engine, WORKSPACE, age=old)
    await upload_row(engine, WORKSPACE, age=new)
    await upload_row(engine, WORKSPACE, conversation_id=uuid.uuid4(), age=old)
    await _file(engine, await _job(engine))
    deletions = SqlFileDeletions(engine)

    assert await deletions.mark_unattached(older_than=timedelta(hours=24)) == 1

    assert [file.id for file in await deletions.marked_files(limit=10)] == [forgotten]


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


async def test_yakinda_silinen_alanlar_listelenir(engine: AsyncEngine) -> None:
    recent, old = uuid.uuid4(), uuid.uuid4()
    two_hours_ago = func.now() - timedelta(hours=2)
    async with engine.begin() as connection:
        await connection.execute(
            insert(deleted_accounts).values(workspace_id=recent, user_id=uuid.uuid4())
        )
        await connection.execute(
            insert(deleted_accounts).values(
                workspace_id=old, user_id=uuid.uuid4(), deleted_at=two_hours_ago
            )
        )

    closed = await SqlFileDeletions(engine).closed_workspaces(within=timedelta(hours=1))

    assert closed == [recent]


async def test_kaydi_olan_anahtarlar_bulunur(engine: AsyncEngine) -> None:
    file_id = await _file(engine, await _job(engine))
    recorded = f"{WORKSPACE}/{file_id}"

    found = await SqlFileDeletions(engine).recorded_keys([recorded, f"{WORKSPACE}/{uuid.uuid4()}"])

    assert found == {recorded}


async def test_dosya_satiri_olup_olmadigi_bilinir(engine: AsyncEngine) -> None:
    deletions = SqlFileDeletions(engine)
    assert await deletions.has_files() is False

    await _file(engine, await _job(engine))

    assert await deletions.has_files() is True
