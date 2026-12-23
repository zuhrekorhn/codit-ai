"""Sohbetlerin PostgreSQL'de şifreli saklanması (ports/conversations.py arayüzünün gerçek hali)."""

import uuid
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from itertools import groupby
from typing import Any

from sqlalchemy import Row, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from chat_service.adapters.content_json import from_json, to_json
from chat_service.adapters.owned import visible_to
from chat_service.adapters.tables import (
    conversations,
    idempotency_keys,
    message_contents,
    message_media_files,
    messages,
)
from chat_service.domain.content import Content, TextPart
from chat_service.domain.conversation import (
    AnswerInProgressError,
    ConversationNotFoundError,
    ConversationState,
    ModelPreference,
    NewConversation,
    NewTurn,
    NewVersion,
    RecordedRequest,
    RequestAlreadyRecordedError,
    RequestKey,
)
from chat_service.domain.history import Answer, AttachedImage, Turn
from chat_service.domain.image import ImageOptions
from chat_service.domain.owner import Guest, Owner
from chat_service.domain.route import TaskGuess
from chat_service.ports.content_cipher import ContentCipher, EncryptedValue, Purpose

_OPEN = ("pending", "streaming")


class _KeyTakenError(Exception):
    """Aynı anahtarı başka bir istek önce yazdı."""


class SqlConversationRepository:
    def __init__(self, engine: AsyncEngine, cipher: ContentCipher) -> None:
        self._engine = engine
        self._cipher = cipher

    async def find_request(self, owner: Owner, key: uuid.UUID) -> RecordedRequest | None:
        async with self._engine.connect() as connection:
            row = (
                await connection.execute(
                    select(idempotency_keys).where(
                        idempotency_keys.c.scope_id == owner.scope_id, idempotency_keys.c.key == key
                    )
                )
            ).one_or_none()
        if row is None:
            return None
        value = EncryptedValue(row.key_id, row.request_hash_encrypted)
        request_hash = await self._cipher.decrypt(Purpose.REQUEST_HASH, row.message_id, value)
        return RecordedRequest(request_hash.decode(), row.message_id)

    async def load(self, owner: Owner, conversation_id: uuid.UUID) -> ConversationState:
        async with self._engine.connect() as connection:
            conversation = (
                await connection.execute(
                    select(conversations).where(*_owned(owner, conversation_id))
                )
            ).one_or_none()
            if conversation is None:
                raise ConversationNotFoundError
            rows = (
                await connection.execute(
                    select(messages, message_contents.c.body_encrypted, message_contents.c.key_id)
                    .outerjoin(message_contents, message_contents.c.message_id == messages.c.id)
                    .where(messages.c.conversation_id == conversation_id)
                    .order_by(messages.c.seq, messages.c.variant)
                )
            ).all()
            attached = await _attached_images(connection, conversation_id)
        # Şifre, bağlantı havuza döndükten sonra çözülür. Yeni bir veri anahtarı gerekirse
        # decrypt kendi bağlantısını açar.
        return ConversationState(
            preference=ModelPreference(
                conversation.selection_mode, conversation.selected_model_id, conversation.web_search
            ),
            turns=await self._turns(rows, attached),
            next_seq=rows[-1].seq + 1,
            latest_answer_id=next(row.id for row in reversed(rows) if row.role == "assistant"),
            open_answer_id=next((row.id for row in rows if row.status in _OPEN), None),
        )

    async def start(self, conversation: NewConversation, turn: NewTurn, key: RequestKey) -> None:
        owner = conversation.owner
        owner_columns = (
            {"trial_session_id": owner.trial_session_id}
            if isinstance(owner, Guest)
            else {"workspace_id": owner.workspace_id, "created_by": owner.user_id}
        )
        title = self._cipher.encrypt(Purpose.TITLE, conversation.id, conversation.title.encode())
        request_hash = self._encrypt_hash(key, turn.answer_id)
        async with self._transaction(owner, key) as connection:
            await _record_request(connection, owner, key, turn.answer_id, request_hash)
            await connection.execute(
                insert(conversations).values(
                    id=conversation.id,
                    **owner_columns,
                    title_encrypted=title.ciphertext,
                    title_key_id=title.key_id,
                    selection_mode=conversation.preference.mode,
                    selected_model_id=conversation.preference.model_id,
                    web_search=conversation.preference.web_search,
                )
            )
            await self._insert_turn(connection, conversation.id, turn)

    async def add_turn(
        self,
        owner: Owner,
        conversation_id: uuid.UUID,
        turn: NewTurn,
        key: RequestKey,
        *,
        after: uuid.UUID,
    ) -> None:
        async with self._appending(
            owner, conversation_id, turn.answer_id, key, after
        ) as connection:
            await self._insert_turn(connection, conversation_id, turn)

    async def add_version(
        self,
        owner: Owner,
        conversation_id: uuid.UUID,
        version: NewVersion,
        key: RequestKey,
        *,
        after: uuid.UUID,
    ) -> None:
        async with self._appending(
            owner, conversation_id, version.answer_id, key, after
        ) as connection:
            await self._insert_answer(connection, conversation_id, version, version.variant)

    @asynccontextmanager
    async def _appending(
        self,
        owner: Owner,
        conversation_id: uuid.UUID,
        answer_id: uuid.UUID,
        key: RequestKey,
        after: uuid.UUID,
    ) -> AsyncIterator[AsyncConnection]:
        """Var olan sohbete cevap ekleyen transaction. Sohbet ilerlediyse hiçbir şey yazılmaz."""
        request_hash = self._encrypt_hash(key, answer_id)
        async with self._transaction(owner, key) as connection:
            # Sohbet satırı kilitlenir, aynı sohbete yazan diğer istek burada bekler.
            locked = await connection.execute(
                select(conversations.c.id).where(*_owned(owner, conversation_id)).with_for_update()
            )
            if locked.one_or_none() is None:
                raise ConversationNotFoundError
            await _record_request(connection, owner, key, answer_id, request_hash)
            await _check_not_moved_on(connection, conversation_id, after)
            yield connection
            await connection.execute(
                update(conversations)
                .where(conversations.c.id == conversation_id)
                .values(updated_at=func.now())
            )

    def _encrypt_hash(self, key: RequestKey, answer_id: uuid.UUID) -> EncryptedValue:
        return self._cipher.encrypt(Purpose.REQUEST_HASH, answer_id, key.request_hash.encode())

    @asynccontextmanager
    async def _transaction(self, owner: Owner, key: RequestKey) -> AsyncIterator[AsyncConnection]:
        """Anahtarı başka bir istek yazdıysa geri alır ve o isteğin kaydını hatayla bildirir."""
        try:
            async with self._engine.begin() as connection:
                yield connection
        except _KeyTakenError as error:
            # Kayıt, transaction kapandıktan sonra okunur. decrypt kendi bağlantısını açabilir.
            recorded = await self.find_request(owner, key.key)
            if recorded is None:
                raise RuntimeError("Çakışan istek anahtarı okunamadı") from error
            raise RequestAlreadyRecordedError(recorded) from error

    async def _insert_turn(
        self, connection: AsyncConnection, conversation_id: uuid.UUID, turn: NewTurn
    ) -> None:
        await connection.execute(
            insert(messages).values(
                id=turn.question_id,
                conversation_id=conversation_id,
                seq=turn.seq,
                role="user",
                status="completed",
                **_image_columns(turn.image),
            )
        )
        await self._insert_answer(connection, conversation_id, turn, variant=1)
        await self._insert_content(connection, turn.question_id, turn.question)
        await _insert_attached(connection, turn)

    async def _insert_answer(
        self,
        connection: AsyncConnection,
        conversation_id: uuid.UUID,
        answer: NewTurn | NewVersion,
        variant: int,
    ) -> None:
        await _insert_answer_row(connection, conversation_id, answer, variant)
        if answer.drawing is not None:
            await self._insert_content(connection, answer.answer_id, (TextPart(answer.drawing),))

    async def _insert_content(
        self, connection: AsyncConnection, message_id: uuid.UUID, content: Content
    ) -> None:
        body = self._cipher.encrypt(Purpose.BODY, message_id, to_json(content))
        await connection.execute(
            insert(message_contents).values(
                message_id=message_id, body_encrypted=body.ciphertext, key_id=body.key_id
            )
        )

    async def _turns(
        self, rows: Sequence[Row[Any]], attached: Mapping[uuid.UUID, tuple[AttachedImage, ...]]
    ) -> tuple[Turn, ...]:
        turns = []
        for _, group in groupby(rows, key=lambda row: row.seq):
            question: Content = ()
            image: ImageOptions | None = None
            images: tuple[AttachedImage, ...] = ()
            answers = []
            for row in group:
                content = await self._content(row)
                if row.role == "user":
                    question = content
                    images = attached.get(row.id, ())
                    if row.image_aspect is not None:
                        image = ImageOptions(row.image_aspect, row.image_quality)
                else:
                    is_image = row.media_job_id is not None
                    task = TaskGuess(row.task_type, row.classifier_version)
                    answers.append(
                        Answer(row.variant, row.status, content, is_image=is_image, task=task)
                    )
            turns.append(Turn(question, tuple(answers), image, images))
        return tuple(turns)

    async def _content(self, row: Row[Any]) -> Content:
        # Üretilen ve hata alan cevabın içerik satırı yoktur.
        if row.body_encrypted is None:
            return ()
        value = EncryptedValue(row.key_id, row.body_encrypted)
        return from_json(await self._cipher.decrypt(Purpose.BODY, row.id, value))


def _owned(owner: Owner, conversation_id: uuid.UUID) -> tuple[Any, ...]:
    return (
        conversations.c.id == conversation_id,
        *visible_to(owner),
    )


async def _attached_images(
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


async def _insert_attached(connection: AsyncConnection, turn: NewTurn) -> None:
    if turn.attached:
        await connection.execute(
            insert(message_media_files),
            [
                {
                    "message_id": turn.question_id,
                    "file_id": image.file_id,
                    "position": position,
                    "width": image.width,
                    "height": image.height,
                }
                for position, image in enumerate(turn.attached)
            ],
        )


async def _record_request(
    connection: AsyncConnection,
    owner: Owner,
    key: RequestKey,
    answer_id: uuid.UUID,
    request_hash: EncryptedValue,
) -> None:
    """Anahtarı yazar. Aynı anahtarı yazan başka bir istek sürüyorsa onun bitmesini bekler."""
    inserted = await connection.execute(
        insert(idempotency_keys)
        .values(
            scope_id=owner.scope_id,
            key=key.key,
            request_hash_encrypted=request_hash.ciphertext,
            key_id=request_hash.key_id,
            message_id=answer_id,
        )
        .on_conflict_do_nothing()
        .returning(idempotency_keys.c.key)
    )
    if inserted.one_or_none() is None:
        raise _KeyTakenError


async def _insert_answer_row(
    connection: AsyncConnection,
    conversation_id: uuid.UUID,
    answer: NewTurn | NewVersion,
    variant: int,
) -> None:
    selection = answer.selection
    await connection.execute(
        insert(messages).values(
            id=answer.answer_id,
            conversation_id=conversation_id,
            seq=answer.seq,
            variant=variant,
            role="assistant",
            status="pending",
            model_id=selection.primary_model_id,
            selection_mode=selection.mode,
            requested_model_id=selection.requested_model_id,
            task_type=selection.task_type,
            classifier_version=selection.classifier_version,
            reservation_id=answer.reservation_id,
            media_job_id=answer.media_job_id,
            **_image_columns(answer.image),
        )
    )


def _image_columns(image: ImageOptions | None) -> dict[str, str | None]:
    """Görselin ayarı hem kullanıcı mesajına hem cevaba yazılır (SCHEMA.md)."""
    if image is None:
        return {}
    return {"image_aspect": image.aspect, "image_quality": image.quality}


async def _check_not_moved_on(
    connection: AsyncConnection, conversation_id: uuid.UUID, after: uuid.UUID
) -> None:
    """Açık cevap yoksa ve son cevap hâlâ geçmişin okunduğu andaki cevapsa geçer.

    Sıra numarasına bakmak yetmez. Yeniden üretilen cevap sırayı değil, geçmişi değiştirir.
    """
    latest = (
        await connection.execute(
            select(messages.c.id, messages.c.status)
            .where(messages.c.conversation_id == conversation_id, messages.c.role == "assistant")
            .order_by(messages.c.seq.desc(), messages.c.variant.desc())
            .limit(1)
        )
    ).one()
    if latest.status in _OPEN or latest.id != after:
        raise AnswerInProgressError(latest.id)
