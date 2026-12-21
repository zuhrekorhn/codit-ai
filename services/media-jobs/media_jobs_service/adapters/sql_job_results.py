"""Başlamış işin sonucunun yazılması (ports/job_results.py'nin gerçek hali, SCHEMA.md "İşin
kapanması").

Sıra: önce işin koşullu UPDATE'i, 1 satır dönerse aynı transaction'da dosyanın satırı ve olay.
0 satır dönerse işi başka biri kapatmıştır ya da önceki deneme commit olmuştur. Hangisi olduğu
aynı transaction'da işin son haline bakılarak bulunur. Böylece olay her zaman tektir.
"""

from datetime import datetime, timedelta

from codit_platform.outbox import write_event
from sqlalchemy import exists, func, select, update
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from media_jobs_service.adapters.sql_jobs import short_session
from media_jobs_service.adapters.tables import media_files, media_jobs, outbox
from media_jobs_service.domain.amounts import Amounts
from media_jobs_service.domain.events import completed_payload, failed_payload
from media_jobs_service.domain.job import ErrorCode, Job
from media_jobs_service.ports.job_results import Completed, Failed, NewFile, ResultRejectedError


class SqlJobResults:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def complete(self, job: Job, file: NewFile, amounts: Amounts) -> Completed:
        try:
            async with short_session(self._engine) as session:
                now = await _now(session)
                if not await _close(session, job, now, amounts, status="completed"):
                    # Önceki denemenin commit'i olduysa dosyanın satırı da vardır.
                    if await _status(session, job) == "completed" and await _has_file(session, job):
                        return "saved"
                    return "closed"
                await session.execute(
                    media_files.insert().values(
                        id=file.id,
                        job_id=job.id,
                        workspace_id=job.workspace_id,
                        conversation_id=job.conversation_id,
                        origin="generated",
                        object_key=file.object_key,
                        content_type=file.content_type,
                        size_bytes=file.size_bytes,
                        width=file.width,
                        height=file.height,
                        key_encrypted=file.key_encrypted,
                        master_key_id=file.master_key_id,
                    )
                )
                await write_event(
                    session,
                    outbox,
                    event_type="media.completed",
                    event_version=1,
                    payload=completed_payload(job, amounts, [file.id], _latency_ms(job, now)),
                )
                return "saved"
        except (IntegrityError, DataError):
            raise ResultRejectedError from None

    async def fail(self, job: Job, code: ErrorCode, amounts: Amounts) -> Failed:
        try:
            async with short_session(self._engine) as session:
                now = await _now(session)
                if not await _close(session, job, now, amounts, status="failed", code=code):
                    return "completed" if await _status(session, job) == "completed" else "closed"
                await write_event(
                    session,
                    outbox,
                    event_type="media.failed",
                    event_version=1,
                    payload=failed_payload(job, code, amounts, _latency_ms(job, now)),
                )
                return "failed"
        except (IntegrityError, DataError):
            raise ResultRejectedError from None


async def _now(session: AsyncSession) -> datetime:
    now: datetime = (await session.execute(select(func.now()))).scalar_one()
    return now


async def _close(
    session: AsyncSession,
    job: Job,
    now: datetime,
    amounts: Amounts,
    *,
    status: str,
    code: ErrorCode | None = None,
) -> bool:
    """İş hâlâ running ise kapatır. Kapattıysa True."""
    statement = (
        update(media_jobs)
        .where(media_jobs.c.id == job.id, media_jobs.c.status == "running")
        .values(
            status=status,
            error_code=code,
            input_tokens=amounts.input_tokens,
            output_tokens=amounts.output_tokens,
            cost=amounts.cost,
            platform_cost=amounts.platform_cost,
            cost_notes=list(amounts.cost_notes),
            usage_estimated=amounts.usage_estimated,
            finished_at=now,
        )
        .returning(media_jobs.c.id)
    )
    return (await session.execute(statement)).first() is not None


async def _status(session: AsyncSession, job: Job) -> str:
    statement = select(media_jobs.c.status).where(media_jobs.c.id == job.id)
    status: str = (await session.execute(statement)).scalar_one()
    return status


async def _has_file(session: AsyncSession, job: Job) -> bool:
    statement = select(exists().where(media_files.c.job_id == job.id))
    found: bool = (await session.execute(statement)).scalar_one()
    return found


def _latency_ms(job: Job, now: datetime) -> int:
    if job.started_at is None:
        raise ValueError("Başlamış işin started_at değeri olmalı")
    return round((now - job.started_at) / timedelta(milliseconds=1))
