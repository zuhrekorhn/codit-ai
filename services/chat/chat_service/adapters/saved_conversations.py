"""Sohbetlerin listelenmesi ve okunması (ports/saved_conversations.py'nin gerçek hali)."""

import uuid
from typing import Any

from sqlalchemy import Row, select, tuple_
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.tables import conversations
from chat_service.domain.conversation import Conversation, ListPosition, ModelPreference
from chat_service.ports.content_cipher import ContentCipher, EncryptedValue, Purpose


class SqlSavedConversations:
    def __init__(self, engine: AsyncEngine, cipher: ContentCipher) -> None:
        self._engine = engine
        self._cipher = cipher

    async def latest(
        self, workspace_id: uuid.UUID, *, after: ListPosition | None, limit: int
    ) -> list[Conversation]:
        # Aynı anda güncellenen iki sohbetin sırasını id belirler, yoksa sayfa arasında
        # biri atlanabilirdi.
        place = tuple_(conversations.c.updated_at, conversations.c.id)
        query = (
            select(conversations)
            .where(*_visible(workspace_id))
            .order_by(conversations.c.updated_at.desc(), conversations.c.id.desc())
            .limit(limit)
        )
        if after is not None:
            query = query.where(place < (after.updated_at, after.id))
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query)).all()
        return [await self._conversation(row) for row in rows]

    async def get(self, workspace_id: uuid.UUID, conversation_id: uuid.UUID) -> Conversation | None:
        query = select(conversations).where(
            conversations.c.id == conversation_id, *_visible(workspace_id)
        )
        async with self._engine.connect() as connection:
            row = (await connection.execute(query)).one_or_none()
        return None if row is None else await self._conversation(row)

    async def _conversation(self, row: Row[Any]) -> Conversation:
        title = EncryptedValue(row.title_key_id, row.title_encrypted)
        return Conversation(
            id=row.id,
            title=(await self._cipher.decrypt(Purpose.TITLE, row.id, title)).decode(),
            preference=ModelPreference(row.selection_mode, row.selected_model_id),
            created_at=row.created_at,
            updated_at=row.updated_at,
        )


def _visible(workspace_id: uuid.UUID) -> tuple[Any, ...]:
    return conversations.c.workspace_id == workspace_id, conversations.c.deleted_at.is_(None)
