"""Mesajların PostgreSQL'den okunup şifresinin çözülmesi (ports/messages.py'nin gerçek hali)."""

import uuid
from typing import Any

from sqlalchemy import Row, Select, func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.content_json import from_json
from chat_service.adapters.tables import (
    conversations,
    message_contents,
    message_ratings,
    messages,
)
from chat_service.domain.message import StoredMessage
from chat_service.ports.content_cipher import ContentCipher, EncryptedValue, Purpose

_versions = messages.alias("versions")
_COLUMNS = (
    messages,
    message_contents.c.body_encrypted,
    message_contents.c.key_id,
    message_ratings.c.rating,
    select(func.count())
    .where(
        _versions.c.conversation_id == messages.c.conversation_id,
        _versions.c.seq == messages.c.seq,
        _versions.c.role == "assistant",
    )
    .scalar_subquery()
    .label("variant_count"),
)


class SqlMessageReader:
    def __init__(self, engine: AsyncEngine, cipher: ContentCipher) -> None:
        self._engine = engine
        self._cipher = cipher

    async def get(self, workspace_id: uuid.UUID, message_id: uuid.UUID) -> StoredMessage | None:
        query = (
            _messages()
            .join(conversations, conversations.c.id == messages.c.conversation_id)
            .where(messages.c.id == message_id, *_visible(workspace_id))
        )
        async with self._engine.connect() as connection:
            row = (await connection.execute(query)).one_or_none()
        return None if row is None else await self._message(row)

    async def turns(
        self,
        workspace_id: uuid.UUID,
        conversation_id: uuid.UUID,
        *,
        before_seq: int | None,
        limit: int,
    ) -> list[StoredMessage] | None:
        in_page = (
            select(messages.c.seq)
            .where(messages.c.conversation_id == conversation_id, messages.c.role == "user")
            .order_by(messages.c.seq.desc())
            .limit(limit)
        )
        if before_seq is not None:
            in_page = in_page.where(messages.c.seq < before_seq)
        query = (
            _messages()
            .where(
                messages.c.conversation_id == conversation_id,
                messages.c.seq.in_(in_page),
            )
            # "assistant" alfabede "user"dan önce gelir, yani cevaplar sorunun üstünde durur.
            .order_by(messages.c.seq.desc(), messages.c.role, messages.c.variant.desc())
        )
        owned = select(conversations.c.id).where(
            conversations.c.id == conversation_id, *_visible(workspace_id)
        )
        async with self._engine.connect() as connection:
            if (await connection.execute(owned)).one_or_none() is None:
                return None
            rows = (await connection.execute(query)).all()
        return [await self._message(row) for row in rows]

    async def _message(self, row: Row[Any]) -> StoredMessage:
        body = b"[]"
        if row.body_encrypted is not None:
            value = EncryptedValue(row.key_id, row.body_encrypted)
            body = await self._cipher.decrypt(Purpose.BODY, row.id, value)
        return StoredMessage(
            id=row.id,
            conversation_id=row.conversation_id,
            seq=row.seq,
            variant=row.variant,
            role=row.role,
            status=row.status,
            finish_reason=row.finish_reason,
            error_code=row.error_code,
            model_id=row.model_id,
            content=from_json(body),
            created_at=row.created_at,
            completed_at=row.completed_at,
            variant_count=row.variant_count,
            rating=row.rating,
        )


def _messages() -> Select[Any]:
    return (
        select(*_COLUMNS)
        .outerjoin(message_contents, message_contents.c.message_id == messages.c.id)
        .outerjoin(message_ratings, message_ratings.c.message_id == messages.c.id)
    )


def _visible(workspace_id: uuid.UUID) -> tuple[Any, ...]:
    return conversations.c.workspace_id == workspace_id, conversations.c.deleted_at.is_(None)
