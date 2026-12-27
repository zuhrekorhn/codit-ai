"""Mesajların PostgreSQL'den okunup şifresinin çözülmesi (ports/messages.py'nin gerçek hali)."""

import uuid
from typing import Any

from sqlalchemy import Row, Select, func, select
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.content_json import from_json, web_search_from_json
from chat_service.adapters.image_columns import image_options
from chat_service.adapters.owned import visible_to
from chat_service.adapters.tables import (
    conversations,
    message_contents,
    message_media_files,
    message_ratings,
    message_reports,
    messages,
)
from chat_service.domain.message import StoredMessage
from chat_service.domain.owner import Owner
from chat_service.ports.content_cipher import ContentCipher, EncryptedValue, Purpose

_versions = messages.alias("versions")
_COLUMNS = (
    messages,
    message_contents.c.body_encrypted,
    message_contents.c.key_id,
    message_ratings.c.rating,
    message_reports.c.message_id.is_not(None).label("is_reported"),
    select(func.count())
    .where(
        _versions.c.conversation_id == messages.c.conversation_id,
        _versions.c.seq == messages.c.seq,
        _versions.c.role == "assistant",
    )
    .scalar_subquery()
    .label("variant_count"),
    select(
        func.array_agg(
            aggregate_order_by(message_media_files.c.file_id, message_media_files.c.position)
        )
    )
    .where(message_media_files.c.message_id == messages.c.id)
    .scalar_subquery()
    .label("file_ids"),
    # Boyutu değiştirilen görselin işi, onu çizen önceki cevabınkiyle aynıdır.
    select(func.count() > 0)
    .where(
        _versions.c.conversation_id == messages.c.conversation_id,
        _versions.c.seq < messages.c.seq,
        _versions.c.media_job_id == messages.c.media_job_id,
    )
    .scalar_subquery()
    .label("is_resized"),
)


class SqlMessageReader:
    def __init__(self, engine: AsyncEngine, cipher: ContentCipher) -> None:
        self._engine = engine
        self._cipher = cipher

    async def get(self, owner: Owner, message_id: uuid.UUID) -> StoredMessage | None:
        query = (
            _messages()
            .join(conversations, conversations.c.id == messages.c.conversation_id)
            .where(messages.c.id == message_id, *visible_to(owner))
        )
        async with self._engine.connect() as connection:
            row = (await connection.execute(query)).one_or_none()
        return None if row is None else await self._message(row)

    async def turns(
        self,
        owner: Owner,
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
            conversations.c.id == conversation_id, *visible_to(owner)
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
            is_reported=row.is_reported,
            image=image_options(row),
            file_ids=tuple(row.file_ids or ()),
            is_resized=row.is_resized,
            web_search=web_search_from_json(body),
        )


def _messages() -> Select[Any]:
    return (
        select(*_COLUMNS)
        .outerjoin(message_contents, message_contents.c.message_id == messages.c.id)
        .outerjoin(message_ratings, message_ratings.c.message_id == messages.c.id)
        .outerjoin(message_reports, message_reports.c.message_id == messages.c.id)
    )
