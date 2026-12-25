"""İş satırlarının PostgreSQL'de saklanması (SCHEMA.md, tbl_media_jobs)."""

import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from codit_platform.outbox import write_event
from sqlalchemy import Row, delete, exists, func, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession

from media_jobs_service.adapters.tables import (
    deleted_accounts,
    job_cancellations,
    media_files,
    media_jobs,
    outbox,
)
from media_jobs_service.domain.amounts import amounts
from media_jobs_service.domain.events import failed_payload
from media_jobs_service.domain.job import Job, JobRequest, PriceCopy
from media_jobs_service.ports.jobs import Cancelled, CancelResult, Opened
from media_jobs_service.ports.media_costs import MediaCost
from media_jobs_service.ports.reservations import WorkspaceClosedError
from media_jobs_service.ports.unavailable import UnavailableError

logger = logging.getLogger(__name__)

# chat createJob'dan 30 saniyede vazgeçer (media-jobs.yaml). Kilit ve sorgu bundan çok önce
# bırakılmalı, yoksa vazgeçilen istekler havuzu doldururdu.
LOCK_TIMEOUT = "2s"
STATEMENT_TIMEOUT = "5s"


@asynccontextmanager
async def short_transaction(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    """Kilidi ve sorguyu sınırlı süre bekleyen transaction. Veritabanı yetişemezse ya da
    havuzda bağlantı yoksa UnavailableError çıkar."""
    try:
        async with engine.begin() as connection:
            await connection.execute(text(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT}'"))
            await connection.execute(text(f"SET LOCAL statement_timeout = '{STATEMENT_TIMEOUT}'"))
            yield connection
    except PoolTimeoutError:
        logger.warning("db.pool_exhausted")
        raise UnavailableError("postgres") from None
    except OperationalError as error:
        # Hata metni yazılmaz, sorgunun değerlerini taşıyabilir. Yalnızca PostgreSQL'in kodu.
        logger.warning("db.unavailable", extra={"sqlstate": getattr(error.orig, "sqlstate", None)})
        raise UnavailableError("postgres") from None


@asynccontextmanager
async def short_session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """short_transaction'ın oturumlu hali. Olay yazan işlemler bunu kullanır, çünkü
    write_event bir oturum ister. Olay iş verisiyle aynı transaction'da kaydedilir."""
    async with short_transaction(engine) as connection, AsyncSession(bind=connection) as session:
        yield session


async def lock_message(connection: AsyncConnection | AsyncSession, message_id: uuid.UUID) -> None:
    """message_id'nin kilidi. İş açma ve iptal aynı kilidi alır. Transaction bitince kalkar."""
    key = func.hashtextextended(f"media-job:{message_id}", 0)
    await connection.execute(select(func.pg_advisory_xact_lock(key)))


class SqlJobs:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def find(self, message_id: uuid.UUID) -> Job | Cancelled | None:
        async with short_transaction(self._engine) as connection:
            return await _find(connection, message_id)

    async def count_open(self) -> int:
        # İki parça, her biri kendi kısmi indeksini kullanır (tables.py).
        waiting = select(func.count()).where(media_jobs.c.status.in_(("reserving", "reserved")))
        running = select(func.count()).where(media_jobs.c.status == "running")
        async with short_transaction(self._engine) as connection:
            total = await connection.scalar(
                select(waiting.scalar_subquery() + running.scalar_subquery())
            )
        return int(total or 0)

    async def open_reserving(
        self, request: JobRequest, cost: MediaCost, max_duration_seconds: int
    ) -> Opened | Cancelled:
        async with short_transaction(self._engine) as connection:
            await lock_message(connection, request.message_id)
            found = await _find(connection, request.message_id)
            if found is not None:
                return found if isinstance(found, Cancelled) else Opened(found, created=False)
            # billing de silinen alanı reddediyor. Kendi listemize de bakılır, çünkü iki servis
            # olayı farklı anlarda işler.
            closed = select(deleted_accounts.c.workspace_id).where(
                deleted_accounts.c.workspace_id == request.workspace_id
            )
            if await connection.scalar(closed) is not None:
                raise WorkspaceClosedError
            row = (
                await connection.execute(
                    insert(media_jobs)
                    .values(_new_row(request, cost, max_duration_seconds))
                    .returning(*media_jobs.c)
                )
            ).one()
        return Opened(job_from_row(row), created=True)

    async def mark_reserved(self, job_id: uuid.UUID, reservation_id: uuid.UUID) -> Job | None:
        statement = (
            update(media_jobs)
            .where(media_jobs.c.id == job_id, media_jobs.c.status == "reserving")
            .values(status="reserved", reservation_id=reservation_id)
            .returning(*media_jobs.c)
        )
        async with short_transaction(self._engine) as connection:
            row = (await connection.execute(statement)).one_or_none()
        return None if row is None else job_from_row(row)

    async def mark_running(self, job_id: uuid.UUID) -> Job | None:
        statement = (
            update(media_jobs)
            .where(media_jobs.c.id == job_id, media_jobs.c.status == "reserved")
            .values(status="running", started_at=func.now(), file_id=func.uuidv7())
            .returning(*media_jobs.c)
        )
        async with short_transaction(self._engine) as connection:
            row = (await connection.execute(statement)).one_or_none()
        return None if row is None else job_from_row(row)

    async def delete_reserving(self, job_id: uuid.UUID) -> None:
        statement = delete(media_jobs).where(
            media_jobs.c.id == job_id, media_jobs.c.status == "reserving"
        )
        async with short_transaction(self._engine) as connection:
            await connection.execute(statement)

    async def read_locked(self, job_id: uuid.UUID, message_id: uuid.UUID) -> Job | None:
        async with short_transaction(self._engine) as connection:
            await lock_message(connection, message_id)
            row = (
                await connection.execute(select(media_jobs).where(media_jobs.c.id == job_id))
            ).one_or_none()
        return None if row is None else job_from_row(row)

    async def cancel_unstarted(self, message_id: uuid.UUID) -> CancelResult:
        async with short_session(self._engine) as session:
            await lock_message(session, message_id)
            statement = select(media_jobs).where(media_jobs.c.message_id == message_id)
            row = (await session.execute(statement.with_for_update())).one_or_none()
            if row is None:
                # İş açılmadan gelen iptal. Sonradan gelen createJob 409 job_cancelled alır.
                await session.execute(
                    pg_insert(job_cancellations)
                    .values(message_id=message_id)
                    .on_conflict_do_nothing()
                )
                return CancelResult("traced", None)
            job = job_from_row(row)
            if job.status == "running":
                return CancelResult("running", job.id)
            if job.error_code == "not_started":
                return CancelResult("not_started", job.id)
            if not job.is_open:
                return CancelResult("finished", job.id)
            await close_not_started(session, job)
            return CancelResult("closed", job.id)

    async def file_ids(self, job_id: uuid.UUID) -> list[uuid.UUID]:
        statement = (
            select(media_files.c.id)
            .where(media_files.c.job_id == job_id, media_files.c.deleted_at.is_(None))
            .order_by(media_files.c.created_at, media_files.c.id)
        )
        async with short_transaction(self._engine) as connection:
            return list((await connection.scalars(statement)).all())


async def close_not_started(session: AsyncSession, job: Job) -> None:
    """Hiç başlamayan işi failed (not_started) yapar ve media.failed'i aynı transaction'da
    yazar. Tutar kesin 0, sağlayıcıya gidilmedi. Çağıran kilidi almış ve işi okumuştur."""
    closed = amounts("not_started", job.price)
    await session.execute(
        update(media_jobs)
        .where(media_jobs.c.id == job.id, media_jobs.c.status.in_(("reserving", "reserved")))
        .values(
            status="failed",
            error_code="not_started",
            cost=closed.cost,
            platform_cost=closed.platform_cost,
            cost_notes=list(closed.cost_notes),
            finished_at=func.now(),
        )
    )
    await write_event(
        session,
        outbox,
        event_type="media.failed",
        event_version=1,
        payload=failed_payload(job, "not_started", closed, None),
    )


async def _find(
    connection: AsyncConnection | AsyncSession, message_id: uuid.UUID
) -> Job | Cancelled | None:
    cancelled = exists().where(job_cancellations.c.message_id == message_id)
    if await connection.scalar(select(cancelled)):
        return Cancelled()
    row = (
        await connection.execute(select(media_jobs).where(media_jobs.c.message_id == message_id))
    ).one_or_none()
    return None if row is None else job_from_row(row)


def _new_row(request: JobRequest, cost: MediaCost, max_duration_seconds: int) -> dict[str, Any]:
    price = cost.price
    return {
        "message_id": request.message_id,
        "conversation_id": request.conversation_id,
        "workspace_id": request.workspace_id,
        "user_id": request.user_id,
        "model_id": cost.model_id,
        "requested_model_id": request.model_id,
        "kind": request.kind,
        "gateway_model_name": cost.gateway_model_name,
        "key_id": cost.key_id,
        "options": dict(request.options),
        "size": cost.size,
        "width": cost.width,
        "height": cost.height,
        "prompt_bytes": request.prompt_bytes,
        "status": "reserving",
        "max_duration_seconds": max_duration_seconds,
        "pricing": price.pricing,
        "input_per_mtok": price.input_per_mtok,
        "output_per_mtok": price.output_per_mtok,
        "unit": price.unit,
        "unit_price": price.unit_price,
        "expected_output_tokens": price.expected_output_tokens,
        "typical_input_tokens": price.typical_input_tokens,
        "estimated_cost": price.estimated_cost,
        "typical_cost": price.typical_cost,
    }


def job_from_row(row: Row[Any]) -> Job:
    return Job(
        id=row.id,
        message_id=row.message_id,
        conversation_id=row.conversation_id,
        workspace_id=row.workspace_id,
        user_id=row.user_id,
        model_id=row.model_id,
        requested_model_id=row.requested_model_id,
        kind=row.kind,
        options=dict(row.options),
        gateway_model_name=row.gateway_model_name,
        size=row.size,
        width=row.width,
        height=row.height,
        prompt_bytes=row.prompt_bytes,
        status=row.status,
        error_code=row.error_code,
        reservation_id=row.reservation_id,
        max_duration_seconds=row.max_duration_seconds,
        price=PriceCopy(
            pricing=row.pricing,
            input_per_mtok=row.input_per_mtok,
            output_per_mtok=row.output_per_mtok,
            unit=row.unit,
            unit_price=row.unit_price,
            expected_output_tokens=row.expected_output_tokens,
            typical_input_tokens=row.typical_input_tokens,
            estimated_cost=row.estimated_cost,
            typical_cost=row.typical_cost,
        ),
        file_id=row.file_id,
        input_tokens=row.input_tokens,
        output_tokens=row.output_tokens,
        cost=row.cost,
        platform_cost=row.platform_cost,
        cost_notes=tuple(row.cost_notes),
        usage_estimated=row.usage_estimated,
        created_at=row.created_at,
        started_at=row.started_at,
        finished_at=row.finished_at,
        key_id=row.key_id,
    )
