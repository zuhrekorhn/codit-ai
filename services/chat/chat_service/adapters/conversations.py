"""Sohbetlerin PostgreSQL'de şifreli saklanması (ports/conversations.py arayüzünün gerçek hali)."""

import json
import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from chat_service.adapters.tables import (
    conversations,
    idempotency_keys,
    message_contents,
    messages,
)
from chat_service.domain.content import Content
from chat_service.domain.conversation import (
    NewConversation,
    NewTurn,
    RecordedRequest,
    RequestAlreadyRecordedError,
    RequestKey,
)
from chat_service.ports.content_cipher import ContentCipher, Purpose


class SqlConversationRepository:
    def __init__(self, engine: AsyncEngine, cipher: ContentCipher) -> None:
        self._engine = engine
        self._cipher = cipher

    async def find_request(self, workspace_id: uuid.UUID, key: uuid.UUID) -> RecordedRequest | None:
        async with self._engine.connect() as connection:
            return await _recorded_request(connection, workspace_id, key)

    async def start(self, conversation: NewConversation, turn: NewTurn, key: RequestKey) -> None:
        title = self._cipher.encrypt(Purpose.TITLE, conversation.id, conversation.title.encode())
        async with self._engine.begin() as connection:
            await _record_request(connection, conversation.workspace_id, key, turn.answer_id)
            await connection.execute(
                insert(conversations).values(
                    id=conversation.id,
                    workspace_id=conversation.workspace_id,
                    created_by=conversation.created_by,
                    title_encrypted=title.ciphertext,
                    title_key_id=title.key_id,
                    selection_mode=conversation.preference.mode,
                    selected_model_id=conversation.preference.model_id,
                )
            )
            await self._insert_turn(connection, conversation.id, turn)

    async def _insert_turn(
        self, connection: AsyncConnection, conversation_id: uuid.UUID, turn: NewTurn
    ) -> None:
        position = {"conversation_id": conversation_id, "seq": turn.seq}
        selection = turn.selection
        await connection.execute(
            insert(messages).values(
                id=turn.question_id, role="user", status="completed", **position
            )
        )
        await connection.execute(
            insert(messages).values(
                id=turn.answer_id,
                role="assistant",
                status="pending",
                model_id=selection.primary_model_id,
                selection_mode=selection.mode,
                requested_model_id=selection.requested_model_id,
                task_type=selection.task_type,
                classifier_version=selection.classifier_version,
                **position,
            )
        )
        body = self._cipher.encrypt(Purpose.BODY, turn.question_id, _to_json(turn.question))
        await connection.execute(
            insert(message_contents).values(
                message_id=turn.question_id, body_encrypted=body.ciphertext, key_id=body.key_id
            )
        )


async def _recorded_request(
    connection: AsyncConnection, scope_id: uuid.UUID, key: uuid.UUID
) -> RecordedRequest | None:
    row = (
        await connection.execute(
            select(idempotency_keys.c.request_hash, idempotency_keys.c.message_id).where(
                idempotency_keys.c.scope_id == scope_id, idempotency_keys.c.key == key
            )
        )
    ).one_or_none()
    return None if row is None else RecordedRequest(row.request_hash, row.message_id)


async def _record_request(
    connection: AsyncConnection, scope_id: uuid.UUID, key: RequestKey, answer_id: uuid.UUID
) -> None:
    """Anahtarı yazar. Aynı anahtarı yazan başka bir istek sürüyorsa onun bitmesini bekler."""
    inserted = await connection.execute(
        insert(idempotency_keys)
        .values(scope_id=scope_id, key=key.key, request_hash=key.request_hash, message_id=answer_id)
        .on_conflict_do_nothing()
        .returning(idempotency_keys.c.key)
    )
    if inserted.one_or_none() is not None:
        return
    recorded = await _recorded_request(connection, scope_id, key.key)
    if recorded is None:
        raise RuntimeError("Çakışan istek anahtarı okunamadı")
    raise RequestAlreadyRecordedError(recorded)


def _to_json(content: Content) -> bytes:
    parts = [{"type": "text", "text": part.text} for part in content]
    return json.dumps(parts, ensure_ascii=False).encode()
