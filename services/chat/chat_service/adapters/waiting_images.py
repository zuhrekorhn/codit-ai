"""Uzun süredir bekleyen görsel cevapları (ports/media_jobs.py, WaitingImages).

Bekçi bunları bulur ve media-jobs'tan öğrendiği sonucu olay işleyicisiyle aynı koşullu yazmayla
yazar. Görsel için message.* olayı yazılmaz, krediyi ve kaydı media.* olayı kapatır (ADR 0011).
"""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from chat_service.adapters.media_events import close_image
from chat_service.adapters.tables import messages
from chat_service.ports.answers import StorageUnavailableError
from chat_service.ports.media_jobs import ImageResult, WaitingImage

# Bir turda sorulan en çok görsel. Kalanlar sonraki turda gelir.
WAITING_BATCH = 100


class SqlWaitingImages:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def find_waiting(self, older_than: timedelta) -> list[WaitingImage]:
        query = (
            select(messages.c.id, messages.c.media_job_id, messages.c.created_at)
            .where(
                messages.c.role == "assistant",
                messages.c.status == "pending",
                messages.c.media_job_id.is_not(None),
                # created_at'i veritabanı yazar, süre de onun saatiyle ölçülür.
                messages.c.created_at < func.now() - older_than,
            )
            .order_by(messages.c.created_at)
            .limit(WAITING_BATCH)
        )
        async with self._transaction() as session:
            rows = (await session.execute(query)).all()
        return [WaitingImage(row.id, row.media_job_id, row.created_at) for row in rows]

    async def close(self, answer_id: uuid.UUID, job_id: uuid.UUID, result: ImageResult) -> bool:
        async with self._transaction() as session:
            return await close_image(session, answer_id, job_id, result)

    @asynccontextmanager
    async def _transaction(self) -> AsyncIterator[AsyncSession]:
        try:
            async with AsyncSession(self._engine) as session, session.begin():
                yield session
        except (OperationalError, InterfaceError, PoolTimeoutError) as error:
            raise StorageUnavailableError(type(error).__name__) from error
