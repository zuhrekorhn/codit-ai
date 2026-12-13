"""Sohbet açma ve mesaj gönderme. Sırası services/chat/SCHEMA.md'de, "Ayrıntılı sıra" maddesinde."""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from chat_service.application.answer_producer import AnswerProducers
from chat_service.application.answer_stream import AnswerStream
from chat_service.domain.completion import CompletionRequest
from chat_service.domain.content import Content, check_user_content, title_from
from chat_service.domain.conversation import (
    AnswerInProgressError,
    ModelPreference,
    NewConversation,
    NewTurn,
    RecordedRequest,
    RequestAlreadyRecordedError,
    RequestKey,
)
from chat_service.domain.history import Turn, build_history
from chat_service.ports.conversations import ConversationRepository
from chat_service.ports.credits import Credits
from chat_service.ports.model_service import ModelService

# Cevabın süre sınırı (services/chat/SCHEMA.md).
ANSWER_DEADLINE = timedelta(minutes=5)


class RequestKeyReusedError(Exception):
    """Aynı Idempotency-Key farklı bir istekle geldi."""


class RequestReplayedError(Exception):
    """Bu istek daha önce geldi, yeni cevap üretilmez. answer_id ilk isteğin cevabıdır."""

    def __init__(self, answer_id: uuid.UUID) -> None:
        super().__init__()
        self.answer_id = answer_id


@dataclass(frozen=True)
class StartedAnswer:
    """Kaydedilmiş soru ve üretilmeye başlanmış cevap."""

    conversation_id: uuid.UUID
    question_id: uuid.UUID
    answer_id: uuid.UUID
    seq: int
    model_id: uuid.UUID
    stream: AnswerStream


class SendMessage:
    def __init__(
        self,
        conversations: ConversationRepository,
        model: ModelService,
        credits_: Credits,
        producers: AnswerProducers,
        clock: Callable[[], datetime],
    ) -> None:
        self._conversations = conversations
        self._model = model
        self._credits = credits_
        self._producers = producers
        self._clock = clock

    async def start_conversation(
        self,
        workspace_id: uuid.UUID,
        user_id: uuid.UUID,
        content: Content,
        preference: ModelPreference,
        key: RequestKey,
    ) -> StartedAnswer:
        """Sohbeti ilk mesajıyla açar."""
        check_user_content(content)
        await self._check_key(workspace_id, key)
        conversation = NewConversation(
            uuid.uuid4(), workspace_id, user_id, title_from(content), preference
        )
        return await self._answer(
            workspace_id,
            conversation.id,
            content,
            preference,
            previous=(),
            seq=1,
            key=key,
            save=lambda turn: self._conversations.start(conversation, turn, key),
        )

    async def add_message(
        self, workspace_id: uuid.UUID, conversation_id: uuid.UUID, content: Content, key: RequestKey
    ) -> StartedAnswer:
        """Var olan sohbete mesaj ekler. Sohbetin model tercihi kullanılır."""
        check_user_content(content)
        # Anahtar açık cevaptan önce bakılır, yoksa isteğin tekrarı kendi cevabına takılırdı.
        await self._check_key(workspace_id, key)
        state = await self._conversations.load(workspace_id, conversation_id)
        if state.open_answer_id is not None:
            raise AnswerInProgressError(state.open_answer_id)
        return await self._answer(
            workspace_id,
            conversation_id,
            content,
            state.preference,
            previous=state.turns,
            seq=state.next_seq,
            key=key,
            save=lambda turn: self._conversations.add_turn(
                workspace_id, conversation_id, turn, key
            ),
        )

    async def _check_key(self, workspace_id: uuid.UUID, key: RequestKey) -> None:
        recorded = await self._conversations.find_request(workspace_id, key.key)
        if recorded is not None:
            raise _repeated(recorded, key)

    async def _answer(
        self,
        workspace_id: uuid.UUID,
        conversation_id: uuid.UUID,
        content: Content,
        preference: ModelPreference,
        *,
        previous: tuple[Turn, ...],
        seq: int,
        key: RequestKey,
        save: Callable[[NewTurn], Awaitable[None]],
    ) -> StartedAnswer:
        # Yer, krediye ve model'e dokunmadan önce ayrılır (ADR 0011).
        slot = self._producers.acquire()
        try:
            answer_id, question_id = uuid.uuid4(), uuid.uuid4()
            history = tuple(build_history(previous, content))
            estimate = await self._model.estimate(answer_id, preference, history)
            reservation_id = await self._credits.reserve(workspace_id, answer_id, estimate.cost)
            turn = NewTurn(seq, question_id, content, answer_id, estimate.selection, reservation_id)
            try:
                await save(turn)
            except Exception:
                # Mesaj yazılmadı, bu rezervi kapatacak bir olay da çıkmayacak.
                await self._credits.cancel(reservation_id)
                raise
            stream = self._producers.start(
                slot,
                CompletionRequest(
                    answer_id=answer_id,
                    messages=history,
                    selection=estimate.selection,
                    max_output_tokens=estimate.max_output_tokens,
                    deadline_at=self._clock() + ANSWER_DEADLINE,
                ),
            )
        except RequestAlreadyRecordedError as error:
            slot.release()
            raise _repeated(error.recorded, key) from None
        except BaseException:
            slot.release()
            raise
        return StartedAnswer(
            conversation_id,
            question_id,
            answer_id,
            seq,
            estimate.selection.primary_model_id,
            stream,
        )


def _repeated(recorded: RecordedRequest, key: RequestKey) -> Exception:
    if recorded.request_hash != key.request_hash:
        return RequestKeyReusedError()
    return RequestReplayedError(recorded.answer_id)
