"""chat'in conversation.purged olayı: kalıcı silinen sohbetin görselleri (DATA_RETENTION.md).

Sözleşme: contracts/events/conversation.purged.v1.json. Dosyalar olayın transaction'ında
işaretlenir, nesneleri ve satırları silme döngüsü siler (application/file_cleanup.py). Aynı sohbet
için ikinci olay gelebilir, chat karşılaştırmadan sonra olayı yeniden yayınlar. İkincisi bir şey
değiştirmez.
"""

import uuid

from codit_platform.consumer import Event
from pydantic import BaseModel
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from media_jobs_service.adapters.payload import parse_payload
from media_jobs_service.adapters.sql_file_deletions import delete_fileless_jobs, mark_files
from media_jobs_service.adapters.tables import deleted_conversations, media_files, media_jobs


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
