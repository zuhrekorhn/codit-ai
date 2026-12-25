"""Cevabın sonucunun ve olayının PostgreSQL'e yazılması (ports/answers.py'nin gerçek hali)."""

import dataclasses
import uuid
from collections.abc import AsyncIterator, Collection
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any

from codit_platform.outbox import write_event
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from chat_service.adapters.content_json import to_json
from chat_service.adapters.key_costs import key_costs_field
from chat_service.adapters.owned import visible_to
from chat_service.adapters.tables import conversations, message_contents, messages, outbox
from chat_service.domain.completion import AnswerDone, AnswerFailed
from chat_service.domain.content import Content, TextPart
from chat_service.domain.owner import Owner
from chat_service.ports.answers import StaleAnswer, StorageUnavailableError
from chat_service.ports.content_cipher import ContentCipher, Purpose

OPEN = ("pending", "streaming")
# Bekçi görevin bir turda kapatacağı en çok cevap.
STALE_BATCH = 100
# Harcaması öğrenilemeyen hatanın olayı en çok bu kadar bekletilir (adapters/late_spendings.py).
SPENDING_HOLD = timedelta(hours=1)


class SqlOpenAnswers:
    """Cevabın metnine dokunmayan yazmalar. Ana anahtarı olmayan bekçi görev bunu kullanır."""

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def start_streaming(self, answer_id: uuid.UUID) -> None:
        async with self._transaction() as session:
            await session.execute(
                update(messages)
                .where(messages.c.id == answer_id, messages.c.status == "pending")
                .values(status="streaming")
            )

    async def find_stale(self, older_than: timedelta) -> list[StaleAnswer]:
        query = (
            select(messages.c.id, messages.c.model_id)
            .where(
                messages.c.role == "assistant",
                messages.c.status.in_(OPEN),
                # Görselin durumunu media-jobs'un olayı yazar. Ona bekçi değil iş durumu kontrolü
                # bakar (ADR 0011).
                messages.c.media_job_id.is_(None),
                # created_at'i veritabanı yazar, süre de onun saatiyle ölçülür.
                messages.c.created_at < func.now() - older_than,
            )
            .order_by(messages.c.created_at)
            .limit(STALE_BATCH)
        )
        async with self._transaction() as session:
            rows = (await session.execute(query)).all()
        return [StaleAnswer(row.id, row.model_id) for row in rows]

    async def fail(self, answer_id: uuid.UUID, result: AnswerFailed) -> bool:
        async with self._transaction() as session:
            return await _close(session, answer_id, result, status="failed", error_code=result.code)

    @asynccontextmanager
    async def _transaction(self) -> AsyncIterator[AsyncSession]:
        try:
            async with AsyncSession(self._engine) as session, session.begin():
                yield session
        except (OperationalError, InterfaceError, PoolTimeoutError) as error:
            raise StorageUnavailableError(type(error).__name__) from error


class SqlAnswerRepository(SqlOpenAnswers):
    def __init__(self, engine: AsyncEngine, cipher: ContentCipher) -> None:
        super().__init__(engine)
        self._cipher = cipher

    async def request_cancel(self, owner: Owner, answer_id: uuid.UUID) -> bool:
        visible = select(conversations.c.id).where(*visible_to(owner))
        query = (
            update(messages)
            .where(
                messages.c.id == answer_id,
                messages.c.role == "assistant",
                messages.c.status.in_(OPEN),
                # Görsel durdurulamaz, işaret de konmaz.
                messages.c.media_job_id.is_(None),
                messages.c.conversation_id.in_(visible),
            )
            # İkinci istek ilkinin zamanını değiştirmez.
            .values(cancel_requested_at=func.coalesce(messages.c.cancel_requested_at, func.now()))
            .returning(messages.c.id)
        )
        async with self._transaction() as session:
            return (await session.execute(query)).one_or_none() is not None

    async def find_cancelled(self, answer_ids: Collection[uuid.UUID]) -> list[uuid.UUID]:
        query = select(messages.c.id).where(
            messages.c.id.in_(answer_ids), messages.c.cancel_requested_at.is_not(None)
        )
        async with self._transaction() as session:
            return list((await session.execute(query)).scalars())

    async def complete(self, answer_id: uuid.UUID, result: AnswerDone, text: str) -> bool:
        # Hiç metin gelmeden biten cevabın içeriği boş listedir (contracts/openapi/chat.yaml).
        content: Content = (TextPart(text),) if text else ()
        body = self._cipher.encrypt(Purpose.BODY, answer_id, to_json(content, result.web_search))
        async with self._transaction() as session:
            closed = await _close(
                session,
                answer_id,
                result,
                status="cancelled" if result.finish_reason == "cancelled" else "completed",
                finish_reason=result.finish_reason,
            )
            if closed:
                await session.execute(
                    insert(message_contents).values(
                        message_id=answer_id, body_encrypted=body.ciphertext, key_id=body.key_id
                    )
                )
        return closed


async def _close(
    session: AsyncSession, answer_id: uuid.UUID, result: AnswerDone | AnswerFailed, **values: str
) -> bool:
    """Açık cevabı kapatır ve olayını yazar. Cevap açık değilse hiçbir şey yapmadan False döner."""
    row = (
        await session.execute(
            update(messages)
            .where(messages.c.id == answer_id, messages.c.status.in_(OPEN))
            .values(
                model_id=result.model_id,
                fallback_from_model_id=result.fallback_from_model_id,
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
                completed_at=func.now(),
                **values,
            )
            .returning(messages)
        )
    ).one_or_none()
    if row is None:
        return False
    owner = (
        await session.execute(
            select(
                conversations.c.workspace_id,
                conversations.c.created_by,
                conversations.c.trial_session_id,
            ).where(conversations.c.id == row.conversation_id)
        )
    ).one()
    # İsteğin nereden geldiğine bakılır, sohbetin şu anki sahibine değil. Misafirin cevabı
    # akarken sohbet bir hesaba bağlanabilir, o cevap yine ücretsiz denemenindir.
    is_trial = row.selection_mode == "trial"
    payload: dict[str, Any] = {
        "message_id": str(row.id),
        "conversation_id": str(row.conversation_id),
        "workspace_id": None if is_trial else str(owner.workspace_id),
        "user_id": None if is_trial else str(owner.created_by),
        "trial_session_id": str(owner.trial_session_id) if is_trial else None,
        "reservation_id": _text(row.reservation_id),
        "selection_mode": row.selection_mode,
        "requested_model_id": _text(row.requested_model_id),
        "task_type": row.task_type,
        "classifier_version": row.classifier_version,
        # Sonucun alanları olaydakilerle aynı adı taşır, yalnızca hata kodunun adı farklı.
        **dataclasses.asdict(result),
        "model_id": str(result.model_id),
        "fallback_from_model_id": _text(result.fallback_from_model_id),
    }
    # Kaynaklar mesajın içeriğidir, olaya girmez.
    payload.pop("sources", None)
    del payload["key_costs"]
    payload |= key_costs_field(result.key_costs)
    hold = timedelta(0)
    if isinstance(result, AnswerFailed):
        payload["error_code"] = payload.pop("code")
        if result.spending_unknown:
            hold = SPENDING_HOLD
    if result.cost_notes is None:
        # Alan hiç yazılmazsa notu usage çıkarır. Boş liste yazılsaydı tutar kesin görünürdü.
        del payload["cost_notes"]
    await write_event(
        session,
        outbox,
        event_type="message.failed" if isinstance(result, AnswerFailed) else "message.completed",
        event_version=1,
        payload=payload,
        hold=hold,
    )
    return True


def _text(value: uuid.UUID | None) -> str | None:
    return None if value is None else str(value)
