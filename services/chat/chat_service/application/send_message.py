"""Sohbet açma, mesaj gönderme ve cevabı yeniden üretme.

Sırası services/chat/SCHEMA.md'de, "Ayrıntılı sıra" maddesinde.
"""

import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from chat_service.application.answer_producer import AnswerProducers
from chat_service.application.answer_stream import AnswerStream
from chat_service.application.read_messages import ReadMessages
from chat_service.domain.completion import CompletionRequest
from chat_service.domain.content import (
    GUEST_MAX_CHARACTERS,
    GUEST_MAX_OUTPUT_TOKENS,
    MAX_CHARACTERS,
    Content,
    check_user_content,
    title_from,
)
from chat_service.domain.conversation import (
    AnswerInProgressError,
    CannotRegenerateError,
    ModelPreference,
    NewConversation,
    NewTurn,
    NewVersion,
    RecordedRequest,
    RequestAlreadyRecordedError,
    RequestKey,
    Selection,
)
from chat_service.domain.history import HistoryMessage, build_history
from chat_service.domain.owner import Guest, Owner
from chat_service.ports.answer_limit import AnswerLimit
from chat_service.ports.conversations import ConversationRepository
from chat_service.ports.credits import Credits
from chat_service.ports.model_service import ModelService
from chat_service.ports.trial_allowance import TrialAllowance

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
class _Place:
    """Cevabın sohbetteki yeri."""

    conversation_id: uuid.UUID
    # Bu istekle kaydedilen soru. Yeniden üretmede yeni soru yoktur.
    question_id: uuid.UUID | None
    seq: int
    variant: int


@dataclass(frozen=True)
class _Request:
    """Cevabı isteyen istek. Misafirin ücretsiz hakkı bu kimlikle düşer."""

    id: uuid.UUID
    key: RequestKey
    # Misafir hata veren cevabı yeniden istiyorsa hak düşen ilk sorunun kimliği.
    retry_of: uuid.UUID | None = None


@dataclass(frozen=True)
class StartedAnswer(_Place):
    """Kaydedilmiş ve üretilmeye başlanmış cevap."""

    answer_id: uuid.UUID
    model_id: uuid.UUID
    stream: AnswerStream


class SendMessage:
    def __init__(
        self,
        conversations: ConversationRepository,
        read: ReadMessages,
        model: ModelService,
        credits_: Credits,
        allowance: TrialAllowance,
        limit: AnswerLimit,
        producers: AnswerProducers,
        clock: Callable[[], datetime],
    ) -> None:
        self._conversations = conversations
        self._read = read
        self._model = model
        self._credits = credits_
        self._allowance = allowance
        self._limit = limit
        self._producers = producers
        self._clock = clock

    async def start_conversation(
        self,
        owner: Owner,
        content: Content,
        preference: ModelPreference,
        key: RequestKey,
    ) -> StartedAnswer:
        """Sohbeti ilk mesajıyla açar."""
        _check_content(owner, content)
        await self._check_key(owner, key)
        conversation = NewConversation(uuid.uuid4(), owner, title_from(content), preference)
        question_id = _request_id(owner, key)
        return await self._answer(
            owner,
            _Place(conversation.id, question_id, seq=1, variant=1),
            build_history((), content),
            preference,
            _Request(question_id, key),
            save=lambda answer_id, selection, reservation_id: self._conversations.start(
                conversation,
                NewTurn(1, question_id, content, answer_id, selection, reservation_id),
                key,
            ),
        )

    async def add_message(
        self,
        owner: Owner,
        conversation_id: uuid.UUID,
        content: Content,
        key: RequestKey,
    ) -> StartedAnswer:
        """Var olan sohbete mesaj ekler. Sohbetin model tercihi kullanılır."""
        _check_content(owner, content)
        # Anahtar açık cevaptan önce bakılır, yoksa isteğin tekrarı kendi cevabına takılırdı.
        await self._check_key(owner, key)
        state = await self._conversations.load(owner, conversation_id)
        if state.open_answer_id is not None:
            raise AnswerInProgressError(state.open_answer_id)
        question_id, seq = _request_id(owner, key), state.next_seq
        return await self._answer(
            owner,
            _Place(conversation_id, question_id, seq, variant=1),
            build_history(state.turns, content),
            state.preference,
            _Request(question_id, key),
            save=lambda answer_id, selection, reservation_id: self._conversations.add_turn(
                owner,
                conversation_id,
                NewTurn(seq, question_id, content, answer_id, selection, reservation_id),
                key,
                after=state.latest_answer_id,
            ),
        )

    async def regenerate(
        self, owner: Owner, message_id: uuid.UUID, key: RequestKey
    ) -> StartedAnswer:
        """Son sıranın cevabını yeniden üretir. message_id o sıranın herhangi bir sürümü olabilir.

        Mesaj yoksa MessageNotFoundError, son sıranın cevabı değilse CannotRegenerateError verir.
        Misafir için cevap hata vermiş de olmalıdır, yeni ücretsiz hak düşmez.
        """
        await self._check_key(owner, key)
        message = await self._read.one(owner, message_id)
        conversation_id, seq = message.conversation_id, message.seq
        state = await self._conversations.load(owner, conversation_id)
        if message.role != "assistant" or seq + 1 != state.next_seq:
            raise CannotRegenerateError(message_id)
        if state.open_answer_id is not None:
            raise AnswerInProgressError(state.open_answer_id)
        *previous, turn = state.turns
        retry_of = None
        if isinstance(owner, Guest):
            # Misafir yalnızca bizim hatamızla yarım kalan cevabı yeniden isteyebilir.
            if turn.answers[-1].status != "failed":
                raise CannotRegenerateError(message_id)
            retry_of = await self._question_id(owner, conversation_id, seq)
        variant = max(answer.variant for answer in turn.answers) + 1
        return await self._answer(
            owner,
            _Place(conversation_id, None, seq, variant),
            # Sıranın önceki sürümleri modele gitmez, yalnızca sorusu gider.
            build_history(previous, turn.question),
            state.preference,
            _Request(_request_id(owner, key), key, retry_of),
            save=lambda answer_id, selection, reservation_id: self._conversations.add_version(
                owner,
                conversation_id,
                NewVersion(seq, variant, answer_id, selection, reservation_id),
                key,
                after=state.latest_answer_id,
            ),
        )

    async def _question_id(self, owner: Owner, conversation_id: uuid.UUID, seq: int) -> uuid.UUID:
        page = await self._read.versions(owner, conversation_id, seq)
        return next(message.id for message in page.items if message.role == "user")

    async def _check_key(self, owner: Owner, key: RequestKey) -> None:
        recorded = await self._conversations.find_request(owner, key.key)
        if recorded is not None:
            raise _repeated(recorded, key)

    async def _answer(
        self,
        owner: Owner,
        place: _Place,
        history: Sequence[HistoryMessage],
        preference: ModelPreference,
        request: _Request,
        *,
        save: Callable[[uuid.UUID, Selection, uuid.UUID | None], Awaitable[None]],
    ) -> StartedAnswer:
        """save cevabın kimliğini, modelin seçimini ve kredi rezervini alıp cevabı kaydeder."""
        # Yer, krediye ve model'e dokunmadan önce ayrılır (ADR 0011).
        slot = self._producers.acquire()
        try:
            # Yalnızca yeni cevap üretecek istek sayılır. Tekrarlanan istek buraya gelmez.
            await self._limit.check(owner.person_id)
            answer_id = uuid.uuid4()
            is_guest = isinstance(owner, Guest)
            estimate = await self._model.estimate(
                answer_id, None if is_guest else preference, history
            )
            reservation_id = await self._pay(owner, request, answer_id, estimate.cost)
            try:
                await save(answer_id, estimate.selection, reservation_id)
            except Exception:
                # Mesaj yazılmadı, bu rezervi kapatacak bir olay da çıkmayacak.
                await self._credits.cancel(reservation_id)
                raise
            stream = self._producers.start(
                slot,
                CompletionRequest(
                    answer_id=answer_id,
                    messages=tuple(history),
                    selection=estimate.selection,
                    max_output_tokens=min(estimate.max_output_tokens, GUEST_MAX_OUTPUT_TOKENS)
                    if is_guest
                    else estimate.max_output_tokens,
                    deadline_at=self._clock() + ANSWER_DEADLINE,
                ),
            )
        except RequestAlreadyRecordedError as error:
            slot.release()
            raise _repeated(error.recorded, request.key) from None
        except BaseException:
            slot.release()
            raise
        return StartedAnswer(
            place.conversation_id,
            place.question_id,
            place.seq,
            place.variant,
            answer_id,
            estimate.selection.primary_model_id,
            stream,
        )

    async def _pay(
        self, owner: Owner, request: _Request, answer_id: uuid.UUID, cost: int
    ) -> uuid.UUID | None:
        """Üyenin kredisinden yer ayırır, misafirin ücretsiz hakkını kullanır."""
        if isinstance(owner, Guest):
            await self._allowance.use(owner, request.id, retry_of=request.retry_of)
            return None
        return await self._credits.reserve(owner, answer_id, cost)


def _check_content(owner: Owner, content: Content) -> None:
    check_user_content(
        content, GUEST_MAX_CHARACTERS if isinstance(owner, Guest) else MAX_CHARACTERS
    )


def _request_id(owner: Owner, key: RequestKey) -> uuid.UUID:
    """Misafirin isteğinin kimliği anahtarından türer. Tekrar gelen istek account'a aynı kimlikle
    gider ve ikinci ücretsiz hakkı düşürmez."""
    if isinstance(owner, Guest):
        return uuid.uuid5(owner.trial_session_id, str(key.key))
    return uuid.uuid4()


def _repeated(recorded: RecordedRequest, key: RequestKey) -> Exception:
    if recorded.request_hash != key.request_hash:
        return RequestKeyReusedError()
    return RequestReplayedError(recorded.answer_id)
