"""media-jobs'un görsel olaylarını cevap mesajına bağlar.

Sözleşme: contracts/events/media.completed.v1.json ve media.failed.v1.json.
Görsel mesajı akmaz, pending'den doğrudan biter (ADR 0011). Bu yüzden yalnızca pending cevap
değişir. Biten cevaba gelen ikinci sonuç ve başka işin olayı bir şey değiştirmez.
"""

import logging
import uuid

from codit_platform.consumer import Event
from pydantic import BaseModel, Field
from sqlalchemy import func, insert, update
from sqlalchemy.ext.asyncio import AsyncSession

from chat_service.adapters.payload import parse_payload
from chat_service.adapters.tables import message_media_files, messages
from chat_service.ports.media_jobs import ImageResult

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
        result = ImageResult("completed", None, job.file_ids, event.occurred_at)
    else:
        result = ImageResult("failed", job.error_code, (), event.occurred_at)
    if not await close_image(session, job.message_id, job.job_id, result):
        # Mesaj yoksa (ör. denetim betiğinin açtığı iş) ya da cevap zaten bittiyse olay geçilir.
        # Bekçi mesajı olaydan önce kapattıysa da buraya düşer, dosyalar aynıdır.
        logger.info("chat.media_skipped", extra={"event_id": str(event.event_id)})


async def close_image(
    session: AsyncSession, message_id: uuid.UUID, job_id: uuid.UUID, result: ImageResult
) -> bool:
    """Görsel cevabını, hâlâ bu işi bekliyorsa kapatır ve dosyalarını sırasıyla bağlar.

    Olay işleyicisi ve bekçi aynı yazmayı kullanır. İkisi yarışırsa yalnızca ilki yazar.
    """
    values: dict[str, object] = {
        "status": result.status,
        "error_code": result.error_code,
        "completed_at": result.completed_at or func.now(),
    }
    closed = await session.execute(
        update(messages)
        .where(
            messages.c.id == message_id,
            messages.c.media_job_id == job_id,
            messages.c.role == "assistant",
            messages.c.status == "pending",
        )
        .values(**values)
        .returning(messages.c.id)
    )
    if closed.one_or_none() is None:
        return False
    if result.file_ids:
        await session.execute(
            insert(message_media_files),
            [
                {"message_id": message_id, "file_id": file_id, "position": position}
                for position, file_id in enumerate(result.file_ids)
            ],
        )
    return True
