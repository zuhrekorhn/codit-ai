"""Başlamış işin sonucunun yazılması, gerçek PostgreSQL'de (adapters/sql_job_results.py)."""

import asyncio
import uuid
from collections.abc import AsyncIterator
from dataclasses import replace
from typing import TYPE_CHECKING, Any

import pytest
from codit_platform.db import create_engine
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.sql_job_results import SqlJobResults
from media_jobs_service.adapters.sql_jobs import SqlJobs, job_from_row
from media_jobs_service.adapters.tables import media_files, media_jobs, metadata, outbox
from media_jobs_service.domain.amounts import Usage, amounts
from media_jobs_service.domain.job import Job, JobRequest, PriceCopy
from media_jobs_service.ports.job_results import NewFile, ResultRejectedError
from media_jobs_service.ports.jobs import Opened
from media_jobs_service.ports.media_costs import MediaCost

if TYPE_CHECKING:
    from conftest import SchemaErrors

pytestmark = pytest.mark.anyio

PRICE = PriceCopy("token", 500_000_000, 3_000_000_000, None, None, 1056, 200, 11_193_000, 3_268_000)
COST = MediaCost(uuid.uuid4(), "gorsel-model", "1024x1024", 1024, 1024, PRICE)
USAGE = Usage(34, 1056)
COMPLETED = amounts("completed", PRICE, USAGE)


@pytest.fixture
async def engine(empty_database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(empty_database_url)
    async with engine.begin() as connection:
        await connection.run_sync(metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
def results(engine: AsyncEngine) -> SqlJobResults:
    return SqlJobResults(engine)


async def _running(engine: AsyncEngine) -> Job:
    """Bir dakika önce başlamış bir iş."""
    request = JobRequest(
        message_id=uuid.uuid4(),
        conversation_id=uuid.uuid4(),
        workspace_id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        model_id=None,
        kind="image",
        options={"aspect": "square", "quality": "medium"},
        prompt_bytes=40,
    )
    opened = await SqlJobs(engine).open_reserving(request, COST, 300)
    assert isinstance(opened, Opened)
    ago = func.now() - text("interval '1 minute'")
    async with engine.begin() as connection:
        row = (
            await connection.execute(
                update(media_jobs)
                .where(media_jobs.c.id == opened.job.id)
                .values(
                    status="running",
                    reservation_id=uuid.uuid4(),
                    started_at=ago,
                    file_id=uuid.uuid4(),
                )
                .returning(*media_jobs.c)
            )
        ).one()
    return job_from_row(row)


def _file(job: Job) -> NewFile:
    assert job.file_id is not None
    return NewFile(
        id=job.file_id,
        object_key=f"{job.workspace_id}/{job.file_id}",
        content_type="image/png",
        size_bytes=5337,
        width=1024,
        height=1024,
        key_encrypted=b"sarilmis-anahtar",
        master_key_id="mk1",
    )


async def _row(engine: AsyncEngine, job: Job) -> Any:
    async with engine.connect() as connection:
        statement = select(media_jobs).where(media_jobs.c.id == job.id)
        return (await connection.execute(statement)).one()


async def _files(engine: AsyncEngine) -> list[Any]:
    async with engine.connect() as connection:
        return list((await connection.execute(select(media_files))).all())


async def _events(engine: AsyncEngine) -> list[Any]:
    async with engine.connect() as connection:
        return list((await connection.execute(select(outbox))).all())


async def _close_by_sweeper(engine: AsyncEngine, job: Job) -> None:
    closed = amounts("interrupted", PRICE)
    async with engine.begin() as connection:
        await connection.execute(
            update(media_jobs)
            .where(media_jobs.c.id == job.id)
            .values(
                status="failed",
                error_code="interrupted",
                cost=closed.cost,
                platform_cost=closed.platform_cost,
                finished_at=func.now(),
            )
        )


async def test_is_tamamlanir_dosyanin_satiri_ve_olayi_ayni_anda_yazilir(
    engine: AsyncEngine, results: SqlJobResults, event_schema_errors: "SchemaErrors"
) -> None:
    job = await _running(engine)

    assert await results.complete(job, _file(job), COMPLETED) == "saved"

    row = await _row(engine, job)
    assert (row.status, row.error_code, row.cost, row.platform_cost) == (
        "completed",
        None,
        COMPLETED.cost,
        0,
    )
    assert (row.input_tokens, row.output_tokens, row.usage_estimated) == (34, 1056, False)
    assert row.finished_at is not None
    [file] = await _files(engine)
    assert (file.id, file.job_id, file.workspace_id, file.conversation_id, file.origin) == (
        job.file_id,
        job.id,
        job.workspace_id,
        job.conversation_id,
        "generated",
    )
    assert (file.key_encrypted, file.master_key_id, file.deleted_at) == (
        b"sarilmis-anahtar",
        "mk1",
        None,
    )
    [event] = await _events(engine)
    assert event.event_type == "media.completed"
    assert event.payload["file_ids"] == [str(job.file_id)]
    assert 59_000 <= event.payload["latency_ms"] <= 65_000
    assert event_schema_errors("media.completed", event.payload) == []


async def test_commit_i_belirsiz_kalan_kayit_yeniden_denenince_olay_tek_kalir(
    engine: AsyncEngine, results: SqlJobResults
) -> None:
    job = await _running(engine)
    await results.complete(job, _file(job), COMPLETED)

    # İlk denemenin cevabı kaybolmuş, görev aynı kaydı yeniden deniyor.
    assert await results.complete(job, _file(job), COMPLETED) == "saved"

    assert len(await _files(engine)) == 1
    assert len(await _events(engine)) == 1


async def test_supurme_once_kapattiysa_dosyanin_satiri_yazilmaz(
    engine: AsyncEngine, results: SqlJobResults
) -> None:
    job = await _running(engine)
    await _close_by_sweeper(engine, job)

    assert await results.complete(job, _file(job), COMPLETED) == "closed"

    assert (await _row(engine, job)).error_code == "interrupted"
    assert (await _files(engine), await _events(engine)) == ([], [])


async def test_supurme_ile_ayni_anda_yazilirsa_once_kilitleyen_kazanir(
    engine: AsyncEngine, results: SqlJobResults
) -> None:
    job = await _running(engine)
    closed = amounts("interrupted", PRICE)

    async with engine.begin() as connection:
        # Süpürme satırı kilitleyip kapatıyor, henüz commit etmedi.
        await connection.execute(
            select(media_jobs.c.id).where(media_jobs.c.id == job.id).with_for_update()
        )
        await connection.execute(
            update(media_jobs)
            .where(media_jobs.c.id == job.id)
            .values(
                status="failed",
                error_code="interrupted",
                cost=closed.cost,
                platform_cost=closed.platform_cost,
                finished_at=func.now(),
            )
        )
        saving = asyncio.create_task(results.complete(job, _file(job), COMPLETED))
        await asyncio.sleep(0.3)
        assert not saving.done()

    assert await saving == "closed"
    assert (await _files(engine), await _events(engine)) == ([], [])


async def test_is_hatasiyla_kapanir_ve_bilinen_ucret_yazilir(
    engine: AsyncEngine, results: SqlJobResults, event_schema_errors: "SchemaErrors"
) -> None:
    job = await _running(engine)
    # Görsel geldi, kaydedilemedi. Sağlayıcı yalnızca görselin token'ını bildirdi.
    failed = amounts("save_failed", PRICE, Usage(None, 1056))

    assert await results.fail(job, "save_failed", failed) == "failed"

    row = await _row(engine, job)
    assert (row.status, row.error_code, row.cost, row.platform_cost) == (
        "failed",
        "save_failed",
        failed.cost,
        failed.platform_cost,
    )
    assert (row.input_tokens, row.output_tokens, row.cost_notes) == (None, 1056, ["cost_unknown"])
    [event] = await _events(engine)
    assert (event.event_type, event.payload["error_code"]) == ("media.failed", "save_failed")
    assert event_schema_errors("media.failed", event.payload) == []


async def test_kapanmis_isin_hatasi_yazilmaz(engine: AsyncEngine, results: SqlJobResults) -> None:
    completed = await _running(engine)
    await results.complete(completed, _file(completed), COMPLETED)
    swept = await _running(engine)
    await _close_by_sweeper(engine, swept)

    assert await results.fail(completed, "save_failed", amounts("save_failed", PRICE)) == (
        "completed"
    )
    assert await results.fail(swept, "timeout", amounts("timeout", PRICE)) == "closed"

    assert (await _row(engine, completed)).status == "completed"
    assert (await _row(engine, swept)).error_code == "interrupted"
    assert len(await _events(engine)) == 1


async def test_kural_ihlali_tekrar_denenmez_ve_hicbir_sey_yazilmaz(
    engine: AsyncEngine, results: SqlJobResults
) -> None:
    job = await _running(engine)
    svg = replace(_file(job), content_type="image/svg+xml")  # type: ignore[arg-type]
    negative = replace(amounts("timeout", PRICE), platform_cost=-1)

    with pytest.raises(ResultRejectedError):
        await results.complete(job, svg, COMPLETED)
    with pytest.raises(ResultRejectedError):
        await results.fail(job, "timeout", negative)

    assert (await _row(engine, job)).status == "running"
    assert (await _files(engine), await _events(engine)) == ([], [])
