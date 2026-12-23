"""chat'in sohbet olayları: mesaja eklenen ve kalıcı silinen sohbetin görselleri.

Sözleşmeler: contracts/events/conversation.files_attached.v1.json ve conversation.purged.v1.json.

conversation.files_attached yüklenen dosyaya sohbetinin kimliğini yazar (ADR 0021). Bağlanmayan
yükleme 24 saat sonra silinir. Olay sohbet silindikten sonra gelirse dosya yine bağlanır, silme
döngüsü onu geç gelen veri olarak siler (sql_file_deletions.py, mark_late).

conversation.purged kalıcı silinen sohbetin görsellerini siler (DATA_RETENTION.md). Dosyalar olayın
transaction'ında işaretlenir, nesneleri ve satırları silme döngüsü siler
(application/file_cleanup.py). Aynı sohbet için ikinci olay gelebilir, chat karşılaştırmadan sonra
olayı yeniden yayınlar. İkincisi bir şey değiştirmez.
"""

import logging
import uuid
from typing import Annotated

from codit_platform.consumer import Event
from pydantic import BaseModel, Field
from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from media_jobs_service.adapters.payload import parse_payload
from media_jobs_service.adapters.sql_file_deletions import delete_fileless_jobs, mark_files
from media_jobs_service.adapters.tables import deleted_conversations, media_files, media_jobs

logger = logging.getLogger(__name__)


class _FilesAttached(BaseModel):
    conversation_id: uuid.UUID
    workspace_id: uuid.UUID
    file_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=5)]


async def attach_files(session: AsyncSession, event: Event) -> None:
    payload = parse_payload(_FilesAttached, event)
    # Aynı dosya iki mesajla birden gönderildiyse ilk gelen sohbette kalır.
    result = await session.execute(
        update(media_files)
        .where(
            media_files.c.id.in_(payload.file_ids),
            media_files.c.workspace_id == payload.workspace_id,
            media_files.c.origin == "uploaded",
            media_files.c.conversation_id.is_(None),
            media_files.c.deleted_at.is_(None),
        )
        .values(conversation_id=payload.conversation_id)
    )
    attached = result.rowcount  # type: ignore[attr-defined]
    if attached < len(payload.file_ids):
        # Olay 12 saatten çok geciktiyse dosya silinmiş olabilir. Hesap silindiyse de buraya düşer.
        logger.warning(
            "files.attach_incomplete",
            extra={"event_id": str(event.event_id), "missing": len(payload.file_ids) - attached},
        )


class _ConversationPurged(BaseModel):
    conversation_id: uuid.UUID
    workspace_id: uuid.UUID


async def purge_conversation(session: AsyncSession, event: Event) -> None:
    payload = parse_payload(_ConversationPurged, event)
    # Sohbet listede kaldıkça silmeden sonra biten işin dosyası da silinir.
    await session.execute(
        insert(deleted_conversations)
        .values(conversation_id=payload.conversation_id, workspace_id=payload.workspace_id)
        .on_conflict_do_nothing()
    )
    # Kimlik başka bir alanın sohbetine aitse o alanın verisine dokunulmaz.
    await mark_files(
        session,
        (media_files.c.conversation_id == payload.conversation_id)
        & (media_files.c.workspace_id == payload.workspace_id),
    )
    await delete_fileless_jobs(
        session,
        (media_jobs.c.conversation_id == payload.conversation_id)
        & (media_jobs.c.workspace_id == payload.workspace_id),
    )
