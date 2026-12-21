"""Kalıcı silinen sohbetin olayı ve günlük karşılaştırmanın sohbet kayıtları.

Sözleşme: contracts/events/conversation.purged.v1.json.
"""

import uuid

from codit_platform.outbox import write_event
from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from chat_service.adapters.tables import conversations, outbox
from chat_service.ports.media_conversations import MediaConversation


async def write_purged(
    session: AsyncSession, conversation_id: uuid.UUID, workspace_id: uuid.UUID
) -> None:
    await write_event(
        session,
        outbox,
        event_type="conversation.purged",
        event_version=1,
        payload={"conversation_id": str(conversation_id), "workspace_id": str(workspace_id)},
    )


class SqlConversationRecords:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def existing(self, conversations_: list[MediaConversation]) -> set[MediaConversation]:
        if not conversations_:
            return set()
        pairs = [(item.conversation_id, item.workspace_id) for item in conversations_]
        key = tuple_(conversations.c.id, conversations.c.workspace_id)
        query = select(conversations.c.id, conversations.c.workspace_id).where(key.in_(pairs))
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query)).all()
        return {MediaConversation(row.id, row.workspace_id) for row in rows}

    async def republish(self, conversations_: list[MediaConversation]) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            for item in conversations_:
                await write_purged(session, item.conversation_id, item.workspace_id)
