"""Mesaja eklenen görsellerin kaydı ve olayı (ADR 0021).

Sözleşme: contracts/events/conversation.files_attached.v1.json.
"""

import uuid
from itertools import groupby

from codit_platform.outbox import write_event
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from chat_service.adapters.tables import message_media_files, messages, outbox
from chat_service.domain.history import AttachedImage


async def attached_images(
    connection: AsyncConnection, conversation_id: uuid.UUID
) -> dict[uuid.UUID, tuple[AttachedImage, ...]]:
    """Kullanıcı mesajlarına eklenen görseller, mesaj kimliğine göre."""
    files = message_media_files.c
    rows = await connection.execute(
        select(files.message_id, files.file_id, files.width, files.height)
        .join(messages, messages.c.id == files.message_id)
        .where(messages.c.conversation_id == conversation_id, messages.c.role == "user")
        .order_by(files.message_id, files.position)
    )
    return {
        message_id: tuple(AttachedImage(row.file_id, row.width, row.height) for row in group)
        for message_id, group in groupby(rows, key=lambda row: row.message_id)
    }


async def attach_images(
    connection: AsyncConnection,
    workspace_id: uuid.UUID,
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    images: tuple[AttachedImage, ...],
) -> None:
    """Mesajın transaction'ında çağrılır. media-jobs görselleri sohbete olayı alınca bağlar."""
    await connection.execute(
        insert(message_media_files),
        [
            {
                "message_id": message_id,
                "file_id": image.file_id,
                "position": position,
                "width": image.width,
                "height": image.height,
            }
            for position, image in enumerate(images)
        ],
    )
    # Oturum bağlantının transaction'ına katılır. Kapanınca onu bitirmez.
    async with AsyncSession(connection) as session:
        await write_event(
            session,
            outbox,
            event_type="conversation.files_attached",
            event_version=1,
            payload={
                "conversation_id": str(conversation_id),
                "workspace_id": str(workspace_id),
                "file_ids": [str(image.file_id) for image in images],
            },
        )
