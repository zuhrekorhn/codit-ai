"""media-jobs'un görsel olaylarını cevap mesajına bağlar.

Sözleşme: contracts/events/media.completed.v1.json ve media.failed.v1.json.
Görsel mesajı akmaz, pending'den doğrudan biter (ADR 0011). Bu yüzden yalnızca pending cevap
değişir. Biten cevaba gelen ikinci sonuç ve başka işin olayı bir şey değiştirmez.
"""

import logging
import uuid

from codit_platform.consumer import Event
from pydantic import BaseModel, Field
from sqlalchemy import insert, update
from sqlalchemy.ext.asyncio import AsyncSession

from chat_service.adapters.payload import parse_payload
from chat_service.adapters.tables import message_media_files, messages

logger = logging.getLogger(__name__)


class _Job(BaseModel):
    job_id: uuid.UUID
    message_id: uuid.UUID
    # media.failed'de yoktur.
    file_ids: tuple[uuid.UUID, ...] = Field(default=())
    error_code: str | None = None


async def link_media(session: AsyncSession, event: Event) -> None:
    job = parse_payload(_Job, event)
    if event.event_type == "media.completed":
        values: dict[str, object] = {"status": "completed"}
    else:
        values = {"status": "failed", "error_code": job.error_code}
    closed = await session.execute(
        update(messages)
        .where(
            messages.c.id == job.message_id,
            messages.c.media_job_id == job.job_id,
            messages.c.role == "assistant",
            messages.c.status == "pending",
        )
        .values(completed_at=event.occurred_at, **values)
        .returning(messages.c.id)
    )
    if closed.one_or_none() is None:
        # Mesaj yoksa (ör. denetim betiğinin açtığı iş) ya da cevap zaten bittiyse olay geçilir.
        logger.info("chat.media_skipped", extra={"event_id": str(event.event_id)})
        return
    if job.file_ids:
        await session.execute(
            insert(message_media_files),
            [
                {"message_id": job.message_id, "file_id": file_id, "position": position}
                for position, file_id in enumerate(job.file_ids)
            ],
        )
