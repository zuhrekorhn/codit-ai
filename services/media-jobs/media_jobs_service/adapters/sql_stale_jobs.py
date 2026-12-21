"""Yarıda kalmış işlerin kapatılması (ports/stale_jobs.py'nin gerçek hali, SCHEMA.md "Süpürme").

Satırlar FOR UPDATE SKIP LOCKED ile alınır. createJob, cancelJob ya da görevin kendisi o anda
satırı yazıyorsa süpürme onu atlar, bir sonraki turda yeniden bakar. Her değişiklik koşullu
yazılır, iki taraf aynı anda yazarsa ilk yazan kazanır.
"""

import uuid
from datetime import datetime, timedelta

from codit_platform.outbox import write_event
from sqlalchemy import ColumnElement, func, select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from media_jobs_service.adapters.sql_jobs import close_not_started, job_from_row, short_session
from media_jobs_service.adapters.tables import media_jobs, outbox
from media_jobs_service.domain.amounts import amounts
from media_jobs_service.domain.events import failed_payload
from media_jobs_service.domain.image_file import object_key
from media_jobs_service.domain.job import Job
from media_jobs_service.ports.stale_jobs import InterruptedJob


class SqlStaleJobs:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def close_unstarted(self, *, older_than: timedelta, limit: int) -> list[uuid.UUID]:
        async with short_session(self._engine) as session:
            jobs = await _stale(
                session,
                media_jobs.c.status.in_(("reserving", "reserved")),
                media_jobs.c.created_at < func.now() - older_than,
                limit=limit,
            )
            for job in jobs:
                await close_not_started(session, job)
        return [job.id for job in jobs]

    async def close_interrupted(self, *, older_than: timedelta, limit: int) -> list[InterruptedJob]:
        async with short_session(self._engine) as session:
            jobs = await _stale(
                session,
                media_jobs.c.status == "running",
                media_jobs.c.started_at < func.now() - older_than,
                limit=limit,
            )
            now: datetime = (await session.execute(select(func.now()))).scalar_one()
            interrupted = []
            for job in jobs:
                if job.started_at is None or job.file_id is None:
                    # Tablonun kuralı running işte ikisini de doldurur.
                    raise ValueError("running işin started_at ve file_id değeri olmalı")
                closed = amounts("interrupted", job.price)
                await session.execute(
                    update(media_jobs)
                    .where(media_jobs.c.id == job.id, media_jobs.c.status == "running")
                    .values(
                        status="failed",
                        error_code="interrupted",
                        cost=closed.cost,
                        platform_cost=closed.platform_cost,
                        cost_notes=list(closed.cost_notes),
                        finished_at=now,
                    )
                )
                latency_ms = round((now - job.started_at) / timedelta(milliseconds=1))
                await write_event(
                    session,
                    outbox,
                    event_type="media.failed",
                    event_version=1,
                    payload=failed_payload(job, "interrupted", closed, latency_ms),
                )
                interrupted.append(
                    InterruptedJob(job.id, object_key(job.workspace_id, job.file_id))
                )
        return interrupted


async def _stale(session: AsyncSession, *conditions: ColumnElement[bool], limit: int) -> list[Job]:
    statement = (
        select(media_jobs)
        .where(*conditions)
        .order_by(media_jobs.c.created_at, media_jobs.c.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    return [job_from_row(row) for row in (await session.execute(statement)).all()]
