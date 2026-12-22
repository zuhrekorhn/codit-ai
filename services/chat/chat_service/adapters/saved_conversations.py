"""Kayıtlı sohbetlerin PostgreSQL'deki hali (ports/saved_conversations.py'nin gerçek hali)."""

import logging
import uuid
from collections.abc import AsyncGenerator, Sequence
from datetime import timedelta
from typing import Any

from sqlalchemy import Row, func, select, tuple_, update
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.owned import owned_by, visible_to
from chat_service.adapters.tables import conversations, messages
from chat_service.domain.conversation import (
    Conversation,
    ConversationChange,
    ConversationNotFoundError,
    ListPosition,
    ModelPreference,
)
from chat_service.domain.message import OPEN_STATUSES
from chat_service.domain.owner import Owner
from chat_service.ports.content_cipher import (
    ContentCipher,
    DecryptionError,
    EncryptedValue,
    Purpose,
)

logger = logging.getLogger(__name__)

# Başlıklar çözülürken servis başka iş yapamaz. Küçük grupların arasında sırayı bırakır.
SCAN_BATCH = 100


class SqlSavedConversations:
    def __init__(self, engine: AsyncEngine, cipher: ContentCipher) -> None:
        self._engine = engine
        self._cipher = cipher

    async def latest(
        self, owner: Owner, *, after: ListPosition | None, limit: int
    ) -> list[Conversation]:
        return [await self._conversation(row) for row in await self._page(owner, after, limit)]

    async def scan(self, owner: Owner, *, limit: int) -> AsyncGenerator[Conversation]:
        after: ListPosition | None = None
        for start in range(0, limit, SCAN_BATCH):
            size = min(SCAN_BATCH, limit - start)
            rows = await self._page(owner, after, size)
            for row in rows:
                try:
                    conversation = await self._conversation(row)
                except DecryptionError:
                    logger.error("conversation.title_unreadable", extra={"id": str(row.id)})
                    continue
                yield conversation
            if len(rows) < size:
                return
            after = ListPosition(rows[-1].updated_at, rows[-1].id)

    async def _page(
        self, owner: Owner, after: ListPosition | None, limit: int
    ) -> Sequence[Row[Any]]:
        # Aynı anda güncellenen iki sohbetin sırasını id belirler, yoksa sayfa arasında
        # biri atlanabilirdi.
        place = tuple_(conversations.c.updated_at, conversations.c.id)
        query = (
            select(conversations)
            .where(*visible_to(owner))
            .order_by(conversations.c.updated_at.desc(), conversations.c.id.desc())
            .limit(limit)
        )
        if after is not None:
            query = query.where(place < (after.updated_at, after.id))
        async with self._engine.connect() as connection:
            return (await connection.execute(query)).all()

    async def get(self, owner: Owner, conversation_id: uuid.UUID) -> Conversation:
        query = select(conversations).where(
            conversations.c.id == conversation_id, *visible_to(owner)
        )
        async with self._engine.connect() as connection:
            row = (await connection.execute(query)).one_or_none()
        if row is None:
            raise ConversationNotFoundError
        return await self._conversation(row)

    async def update(
        self, owner: Owner, conversation_id: uuid.UUID, change: ConversationChange
    ) -> Conversation:
        values: dict[str, Any] = {}
        if change.title is not None:
            title = self._cipher.encrypt(Purpose.TITLE, conversation_id, change.title.encode())
            values = {"title_encrypted": title.ciphertext, "title_key_id": title.key_id}
        visible = (conversations.c.id == conversation_id, *visible_to(owner))
        async with self._engine.begin() as connection:
            # Yeni tercih eskisine bağlı, bu yüzden satır okunurken kilitlenir.
            row = (
                await connection.execute(select(conversations).where(*visible).with_for_update())
            ).one_or_none()
            if row is None:
                raise ConversationNotFoundError
            preference = change.preference(
                ModelPreference(row.selection_mode, row.selected_model_id, row.web_search)
            )
            updated = (
                await connection.execute(
                    update(conversations)
                    .where(conversations.c.id == conversation_id)
                    .values(
                        selection_mode=preference.mode,
                        selected_model_id=preference.model_id,
                        web_search=preference.web_search,
                        **values,
                    )
                    .returning(conversations)
                )
            ).one()
        return await self._conversation(updated)

    async def delete(
        self, owner: Owner, conversation_id: uuid.UUID, keep_for: timedelta
    ) -> uuid.UUID | None:
        owned = (
            conversations.c.id == conversation_id,
            *owned_by(owner),
        )
        async with self._engine.begin() as connection:
            # Sohbet satırı kilitlenir. Aynı anda yazılan mesaj ya bundan önce biter ve cevabı
            # aşağıda bulunur ya da sohbeti silinmiş görüp yazılmaz.
            deleted = await connection.execute(
                update(conversations)
                .where(*owned, conversations.c.deleted_at.is_(None))
                .values(deleted_at=func.now(), purge_after=func.now() + keep_for)
                .returning(conversations.c.id)
            )
            if deleted.one_or_none() is None:
                known = await connection.execute(select(conversations.c.id).where(*owned))
                if known.one_or_none() is None:
                    raise ConversationNotFoundError
                return None
            # Bir sohbette en fazla bir açık cevap olur.
            stopped = await connection.execute(
                update(messages)
                .where(
                    messages.c.conversation_id == conversation_id,
                    messages.c.role == "assistant",
                    messages.c.status.in_(OPEN_STATUSES),
                    # Görsel durdurulamaz, biter ve ücretlendirilir.
                    messages.c.media_job_id.is_(None),
                )
                .values(
                    cancel_requested_at=func.coalesce(messages.c.cancel_requested_at, func.now())
                )
                .returning(messages.c.id)
            )
            answer_id: uuid.UUID | None = stopped.scalar_one_or_none()
        return answer_id

    async def _conversation(self, row: Row[Any]) -> Conversation:
        title = EncryptedValue(row.title_key_id, row.title_encrypted)
        return Conversation(
            id=row.id,
            title=(await self._cipher.decrypt(Purpose.TITLE, row.id, title)).decode(),
            preference=ModelPreference(row.selection_mode, row.selected_model_id, row.web_search),
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
