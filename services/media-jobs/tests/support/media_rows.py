"""Testlerin veritabanına yazdığı iş ve dosya satırları."""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from media_jobs_service.adapters.sql_jobs import SqlJobs
from media_jobs_service.adapters.tables import media_files, media_jobs
from media_jobs_service.domain.job import JobRequest, PriceCopy
from media_jobs_service.ports.jobs import Opened
from media_jobs_service.ports.media_costs import MediaCost

PRICE = PriceCopy("token", 500_000_000, 3_000_000_000, None, None, 1056, 90, 3_213_000, 3_000_000)
COST = MediaCost(uuid.uuid4(), "gorsel-model", "1024x1024", 1024, 1024, PRICE)


async def job_row(
    engine: AsyncEngine,
    workspace_id: uuid.UUID,
    *,
    status: str = "completed",
    conversation_id: uuid.UUID | None = None,
) -> uuid.UUID:
    """status durumunda bir iş. failed iş başlamış ve hata vermiş sayılır."""
    request = JobRequest(
        message_id=uuid.uuid4(),
        conversation_id=conversation_id or uuid.uuid4(),
        workspace_id=workspace_id,
        user_id=uuid.uuid4(),
        model_id=None,
        kind="image",
        options={"aspect": "square", "quality": "low"},
        prompt_bytes=40,
    )
    opened = await SqlJobs(engine).open_reserving(request, COST, 300)
    assert isinstance(opened, Opened)
    changes: dict[str, Any] = {"status": status, "reservation_id": uuid.uuid4()}
    if status in ("running", "completed", "failed"):
        changes |= {"started_at": func.now(), "file_id": uuid.uuid4()}
    if status in ("completed", "failed"):
        changes |= {"finished_at": func.now(), "cost": 833_000, "platform_cost": 0}
    if status == "failed":
        changes["error_code"] = "provider_error"
    async with engine.begin() as connection:
        await connection.execute(
            update(media_jobs).where(media_jobs.c.id == opened.job.id).values(changes)
        )
    return opened.job.id


async def upload_row(
    engine: AsyncEngine,
    workspace_id: uuid.UUID,
    *,
    conversation_id: uuid.UUID | None = None,
    age: timedelta = timedelta(0),
) -> uuid.UUID:
    """Kullanıcının yüklediği, okunabilir bir dosya."""
    file_id = uuid.uuid4()
    async with engine.begin() as connection:
        await connection.execute(
            insert(media_files).values(
                id=file_id,
                workspace_id=workspace_id,
                conversation_id=conversation_id,
                origin="uploaded",
                object_key=f"{workspace_id}/{file_id}",
                content_type="image/jpeg",
                size_bytes=100,
                width=640,
                height=480,
                key_encrypted=b"anahtar",
                master_key_id="k1",
                created_at=func.now() - age,
            )
        )
    return file_id


async def file_row(engine: AsyncEngine, job_id: uuid.UUID) -> uuid.UUID:
    """İşin çalışma alanında ve sohbetinde, okunabilir bir dosya."""
    file_id = uuid.uuid4()
    async with engine.begin() as connection:
        job = (
            await connection.execute(
                select(media_jobs.c.workspace_id, media_jobs.c.conversation_id).where(
                    media_jobs.c.id == job_id
                )
            )
        ).one()
        await connection.execute(
            insert(media_files).values(
                id=file_id,
                job_id=job_id,
                workspace_id=job.workspace_id,
                conversation_id=job.conversation_id,
                origin="generated",
                object_key=f"{job.workspace_id}/{file_id}",
                content_type="image/png",
                size_bytes=100,
                width=1024,
                height=1024,
                key_encrypted=b"anahtar",
                master_key_id="k1",
            )
        )
    return file_id
