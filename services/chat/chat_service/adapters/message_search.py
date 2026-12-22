"""Aranan mesajların PostgreSQL'deki hali (ports/message_search.py'nin gerçek hali)."""

import logging
import uuid
from collections.abc import Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.content_json import from_json
from chat_service.adapters.owned import visible_to
from chat_service.adapters.tables import conversations, message_contents, messages
from chat_service.domain.content import Content
from chat_service.domain.owner import Member
from chat_service.ports.content_cipher import (
    ContentCipher,
    DecryptionError,
    EncryptedValue,
    Purpose,
)
from chat_service.ports.message_search import SearchCandidate

logger = logging.getLogger(__name__)


class SqlSearchableMessages:
    """Bağlantı her okumadan sonra havuza döner, metinler ondan sonra çözülür."""

    def __init__(self, engine: AsyncEngine, cipher: ContentCipher) -> None:
        self._engine = engine
        self._cipher = cipher

    async def conversations(self, owner: Member, limit: int) -> list[uuid.UUID]:
        query = (
            select(conversations.c.id)
            .where(*visible_to(owner))
            .order_by(conversations.c.updated_at.desc(), conversations.c.id.desc())
            .limit(limit)
        )
        async with self._engine.connect() as connection:
            return list((await connection.execute(query)).scalars())

    async def candidates(
        self, owner: Member, conversation_ids: Sequence[uuid.UUID]
    ) -> list[SearchCandidate]:
        query = (
            select(
                messages.c.id,
                messages.c.conversation_id,
                messages.c.seq,
                messages.c.role,
                func.octet_length(message_contents.c.body_encrypted).label("size"),
            )
            .join(conversations, conversations.c.id == messages.c.conversation_id)
            .join(message_contents, message_contents.c.message_id == messages.c.id)
            .where(
                messages.c.conversation_id.in_(conversation_ids),
                *visible_to(owner),
                messages.c.status.in_(("completed", "cancelled")),
                or_(messages.c.role == "user", messages.c.media_job_id.is_(None)),
            )
            # Alfabede "assistant" önce geldiği için cevap sorusundan önce okunur.
            .order_by(messages.c.seq.desc(), messages.c.role, messages.c.variant.desc())
        )
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query)).all()
        found = [
            SearchCandidate(row.id, row.conversation_id, row.seq, row.role, row.size)
            for row in rows
        ]
        order = {id_: place for place, id_ in enumerate(conversation_ids)}
        return sorted(found, key=lambda message: order[message.conversation_id])

    async def contents(
        self, owner: Member, message_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, Content]:
        query = (
            select(message_contents)
            .join(messages, messages.c.id == message_contents.c.message_id)
            .join(conversations, conversations.c.id == messages.c.conversation_id)
            .where(message_contents.c.message_id.in_(message_ids), *visible_to(owner))
        )
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query)).all()
        found = {}
        for row in rows:
            value = EncryptedValue(row.key_id, row.body_encrypted)
            try:
                body = await self._cipher.decrypt(Purpose.BODY, row.message_id, value)
            except DecryptionError:
                logger.error("message.content_unreadable", extra={"id": str(row.message_id)})
                continue
            found[row.message_id] = from_json(body)
        return found

    async def titles(
        self, owner: Member, conversation_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, str]:
        query = select(conversations).where(
            conversations.c.id.in_(conversation_ids), *visible_to(owner)
        )
        async with self._engine.connect() as connection:
            rows = (await connection.execute(query)).all()
        found = {}
        for row in rows:
            value = EncryptedValue(row.title_key_id, row.title_encrypted)
            try:
                title = await self._cipher.decrypt(Purpose.TITLE, row.id, value)
            except DecryptionError:
                logger.error("conversation.title_unreadable", extra={"id": str(row.id)})
                continue
            found[row.id] = title.decode()
        return found
