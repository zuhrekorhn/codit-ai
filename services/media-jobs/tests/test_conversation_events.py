"""Sohbetin kalıcı silinme olayı (conversation.purged), gerçek PostgreSQL ile."""

import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from codit_platform.consumer import Outcome, process_event
from codit_platform.db import create_engine
from media_rows import file_row, job_row
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.cleanup import cleanup_steps
from media_jobs_service.adapters.sql_file_deletions import SqlFileDeletions
from media_jobs_service.adapters.tables import (
    deleted_conversations,
    media_files,
    media_jobs,
    metadata,
    processed_events,
)
from media_jobs_service.worker import HANDLERS

pytestmark = pytest.mark.anyio

EXAMPLES = Path(__file__).parents[3] / "contracts" / "events" / "examples"
WORKSPACE = uuid.uuid4()
PURGED, KEPT = uuid.uuid4(), uuid.uuid4()


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield engine
    await engine.dispose()


def _event(conversation_id: uuid.UUID, workspace_id: uuid.UUID = WORKSPACE) -> bytes:
    path = EXAMPLES / "conversation.purged.v1" / "valid.json"
    event = json.loads(path.read_text(encoding="utf-8"))
    event["event_id"] = str(uuid.uuid4())
    event["payload"] = {"conversation_id": str(conversation_id), "workspace_id": str(workspace_id)}
    return json.dumps(event).encode()


async def _purge(engine: AsyncEngine, body: bytes) -> Outcome:
    return await process_event(engine, processed_events, body, {}, HANDLERS)


async def _readable(engine: AsyncEngine) -> set[uuid.UUID]:
    async with engine.connect() as connection:
        query = select(media_files.c.id).where(media_files.c.key_encrypted.is_not(None))
        return set((await connection.execute(query)).scalars())


async def _jobs(engine: AsyncEngine) -> set[uuid.UUID]:
    async with engine.connect() as connection:
        return set((await connection.execute(select(media_jobs.c.id))).scalars())


async def test_silinen_sohbetin_dosyalari_hemen_okunamaz_olur(engine: AsyncEngine) -> None:
    await file_row(engine, await job_row(engine, WORKSPACE, conversation_id=PURGED))
    kept = await file_row(engine, await job_row(engine, WORKSPACE, conversation_id=KEPT))

    assert await _purge(engine, _event(PURGED)) is Outcome.ACK

    assert await _readable(engine) == {kept}
    async with engine.connect() as connection:
        row = (await connection.execute(select(deleted_conversations))).one()
    assert (row.conversation_id, row.workspace_id) == (PURGED, WORKSPACE)


async def test_baska_alanin_ayni_sohbet_kimligine_dokunulmaz(engine: AsyncEngine) -> None:
    # Kimlik başka bir alanın sohbetine aitse olay o alanın verisini silmez.
    kept = await file_row(engine, await job_row(engine, uuid.uuid4(), conversation_id=PURGED))

    await _purge(engine, _event(PURGED))

    assert await _readable(engine) == {kept}


async def test_sohbetin_dosyasiz_biten_isleri_silinir(engine: AsyncEngine) -> None:
    await job_row(engine, WORKSPACE, status="failed", conversation_id=PURGED)
    other = await job_row(engine, WORKSPACE, status="failed", conversation_id=KEPT)

    await _purge(engine, _event(PURGED))

    assert await _jobs(engine) == {other}


async def test_sohbet_silindikten_sonra_gelen_dosya_da_isaretlenir(engine: AsyncEngine) -> None:
    running = await job_row(engine, WORKSPACE, status="running", conversation_id=PURGED)
    await _purge(engine, _event(PURGED))
    late = await file_row(engine, running)

    assert await SqlFileDeletions(engine).mark_late() == 1

    assert [file.id for file in await SqlFileDeletions(engine).marked_files(limit=10)] == [late]


async def test_ayni_sohbet_icin_ikinci_olay_zararsizdir(engine: AsyncEngine) -> None:
    await file_row(engine, await job_row(engine, WORKSPACE, conversation_id=PURGED))

    # chat olayı karşılaştırmadan sonra yeniden yayınlayabilir, kimliği farklıdır.
    assert await _purge(engine, _event(PURGED)) is Outcome.ACK
    assert await _purge(engine, _event(PURGED)) is Outcome.ACK

    assert len(await SqlFileDeletions(engine).marked_files(limit=10)) == 1


async def test_temizlik_silinen_sohbetleri_de_siler(engine: AsyncEngine) -> None:
    assert "tbl_deleted_conversations" in cleanup_steps(engine)
