"""Hesap silme olayı (user.deleted), gerçek PostgreSQL ile."""

import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from codit_platform.consumer import Outcome, process_event
from codit_platform.db import create_engine
from media_rows import COST, file_row, job_row
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.cleanup import cleanup_steps
from media_jobs_service.adapters.sql_file_deletions import SqlFileDeletions
from media_jobs_service.adapters.sql_jobs import SqlJobs
from media_jobs_service.adapters.tables import (
    deleted_accounts,
    media_files,
    media_jobs,
    metadata,
    processed_events,
)
from media_jobs_service.domain.job import JobRequest
from media_jobs_service.ports.reservations import WorkspaceClosedError
from media_jobs_service.worker import HANDLERS

pytestmark = pytest.mark.anyio

EXAMPLES = Path(__file__).parents[3] / "contracts" / "events" / "examples"
DELETED, OTHER = uuid.uuid4(), uuid.uuid4()
USER = uuid.uuid4()


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield engine
    await engine.dispose()


def _event(**payload: Any) -> bytes:
    event = json.loads((EXAMPLES / "user.deleted.v1" / "valid.json").read_text(encoding="utf-8"))
    event["event_id"] = str(uuid.uuid4())
    event["payload"] |= payload
    return json.dumps(event).encode()


async def _delete(engine: AsyncEngine, body: bytes | None = None) -> Outcome:
    body = body or _event(user_id=str(USER), workspace_ids=[str(DELETED)])
    return await process_event(engine, processed_events, body, {}, HANDLERS)


async def _readable(engine: AsyncEngine) -> set[uuid.UUID]:
    async with engine.connect() as connection:
        query = select(media_files.c.id).where(media_files.c.key_encrypted.is_not(None))
        return set((await connection.execute(query)).scalars())


async def _jobs(engine: AsyncEngine) -> set[uuid.UUID]:
    async with engine.connect() as connection:
        return set((await connection.execute(select(media_jobs.c.id))).scalars())


async def test_silinen_alanin_dosyalari_hemen_okunamaz_olur(engine: AsyncEngine) -> None:
    gone = await file_row(engine, await job_row(engine, DELETED))
    kept = await file_row(engine, await job_row(engine, OTHER))

    assert await _delete(engine) is Outcome.ACK

    assert await _readable(engine) == {kept}
    assert [file.id for file in await SqlFileDeletions(engine).marked_files(limit=10)] == [gone]
    async with engine.connect() as connection:
        row = (await connection.execute(select(deleted_accounts))).one()
    assert (row.workspace_id, row.user_id) == (DELETED, USER)


async def test_dosyasiz_biten_isler_silinir_suren_is_kalir(engine: AsyncEngine) -> None:
    await job_row(engine, DELETED, status="failed")
    running = await job_row(engine, DELETED, status="running")
    other = await job_row(engine, OTHER, status="failed")

    await _delete(engine)

    # Süren işin rezervini süpürme o satırla iptal ediyor. İş bitince geç gelen veri olarak gider.
    assert await _jobs(engine) == {running, other}


async def test_ayni_olay_ikinci_kez_gelirse_atlanir(engine: AsyncEngine) -> None:
    await file_row(engine, await job_row(engine, DELETED))
    body = _event(user_id=str(USER), workspace_ids=[str(DELETED)])

    assert await _delete(engine, body) is Outcome.ACK
    assert await _delete(engine, body) is Outcome.ACK

    assert len(await SqlFileDeletions(engine).marked_files(limit=10)) == 1


async def test_silmeden_sonra_biten_isin_dosyasi_da_isaretlenir(engine: AsyncEngine) -> None:
    running = await job_row(engine, DELETED, status="running")
    await _delete(engine)
    # İş silmeden sonra bitti ve dosyasını yazdı.
    late = await file_row(engine, running)

    assert await SqlFileDeletions(engine).mark_late() == 1

    assert await _readable(engine) == set()
    assert [file.id for file in await SqlFileDeletions(engine).marked_files(limit=10)] == [late]


async def test_silinen_alana_yeni_is_acilmaz(engine: AsyncEngine) -> None:
    await _delete(engine)
    request = JobRequest(
        message_id=uuid.uuid4(),
        conversation_id=uuid.uuid4(),
        workspace_id=DELETED,
        user_id=USER,
        model_id=None,
        kind="image",
        options={"aspect": "square", "quality": "low"},
        prompt_bytes=40,
    )

    with pytest.raises(WorkspaceClosedError):
        await SqlJobs(engine).open_reserving(request, COST, 300)
    assert await _jobs(engine) == set()


async def test_sozlesmeye_uymayan_olay_olu_mektup_kuyruguna_gider(engine: AsyncEngine) -> None:
    body = _event(workspace_ids=["alan-degil"])

    assert await _delete(engine, body) is Outcome.DEAD_LETTER


async def test_temizlik_islenen_olaylari_ve_silinen_hesaplari_da_siler(engine: AsyncEngine) -> None:
    assert {"tbl_processed_events", "tbl_deleted_accounts"} <= set(cleanup_steps(engine))
