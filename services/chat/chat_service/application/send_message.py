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
from chat_service.application.summarized_history import SummarizedHistory
from chat_service.domain.completion import (
    CompletionRequest,
    CostLimitTooLowError,
    Estimate,
    SearchOff,
)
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
from chat_service.domain.history import HistoryMessage, without_images
from chat_service.domain.owner import Guest, Owner
from chat_service.domain.route import NO_GUESS, TaskGuess
from chat_service.domain.summary import Prompt, build_prompt
from chat_service.ports.answer_limit import AnswerLimit
from chat_service.ports.conversations import ConversationRepository
from chat_service.ports.credits import CreditRefusedError, Credits
from chat_service.ports.message_router import MessageRouter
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


class ImageRequestedError(Exception):
    """Üye yazıyla görsel istedi (ADR 0018). Metin cevabı üretilmez, görseli SendImage oluşturur.

    İstek hız sınırında sayılmıştır. drawing çizilecek görselin tarifidir.
    """

    def __init__(self, drawing: str) -> None:
        # Tarif hata metnine konmaz, log'a düşebilirdi.
        super().__init__()
        self.drawing = drawing


class MembershipRequiredError(Exception):
    """Misafir görsel istedi. Görsel üyelere açıktır."""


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
class _Reserved:
    """billing'de yeri ayrılmış, henüz kaydedilmemiş cevap."""

    answer_id: uuid.UUID
    estimate: Estimate
    # Misafirde None, onun yalnızca günlük frende yeri vardır.
    reservation_id: uuid.UUID | None
    is_shortened: bool = False


@dataclass(frozen=True)
class StartedAnswer(_Place):
    """Kaydedilmiş ve üretilmeye başlanmış cevap."""

    answer_id: uuid.UUID
    model_id: uuid.UUID
    # Kredi tam uzunluktaki cevaba yetmedi, cevap kalan krediye göre kısa tutulacak.
    is_shortened: bool
    web_search_off: SearchOff | None
    stream: AnswerStream


class SendMessage:
    def __init__(
        self,
        conversations: ConversationRepository,
        read: ReadMessages,
        model: ModelService,
        router: MessageRouter,
        credits_: Credits,
        allowance: TrialAllowance,
        limit: AnswerLimit,
        producers: AnswerProducers,
        history: SummarizedHistory,
        clock: Callable[[], datetime],
    ) -> None:
        self._conversations = conversations
        self._read = read
        self._model = model
        self._router = router
        self._credits = credits_
        self._allowance = allowance
        self._limit = limit
        self._producers = producers
        self._history = history
        self._clock = clock

    async def start_conversation(
        self,
        owner: Owner,
        content: Content,
        preference: ModelPreference,
        key: RequestKey,
    ) -> StartedAnswer:
        """Sohbeti ilk mesajıyla açar. Mesaj görsel istiyorsa ImageRequestedError verir."""
        _check_content(owner, content)
        await self._check_key(owner, key)
        conversation = NewConversation(uuid.uuid4(), owner, title_from(content), preference)
        question_id = _request_id(owner, key)
        return await self._answer(
            owner,
            _Place(conversation.id, question_id, seq=1, variant=1),
            build_prompt((), content, ()),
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
        """Var olan sohbete mesaj ekler. Sohbetin model tercihi kullanılır.

        Mesaj görsel istiyorsa ImageRequestedError verir.
        """
        _check_content(owner, content)
        # Anahtar açık cevaptan önce bakılır, yoksa isteğin tekrarı kendi cevabına takılırdı.
        await self._check_key(owner, key)
        state = await self._conversations.load(owner, conversation_id)
        if state.open_answer_id is not None:
            raise AnswerInProgressError(state.open_answer_id)
        question_id, seq = _request_id(owner, key), state.next_seq
        started = await self._answer(
            owner,
            _Place(conversation_id, question_id, seq, variant=1),
            await self._history.prompt(owner, conversation_id, state.turns, content),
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
        self._history.prepare(owner, conversation_id, state.turns, started.model_id)
        return started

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
        if turn.image is not None:
            # Görseli SendImage yeniden oluşturur. Buraya gelirse uç yanlış yöne gitmiştir.
            raise CannotRegenerateError(message_id)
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
            await self._history.prompt(
                owner, conversation_id, previous, turn.question, turn.attached
            ),
            state.preference,
            _Request(_request_id(owner, key), key, retry_of),
            save=lambda answer_id, selection, reservation_id: self._conversations.add_version(
                owner,
                conversation_id,
                NewVersion(seq, variant, answer_id, selection, reservation_id),
                key,
                after=state.latest_answer_id,
            ),
            task=turn.answers[-1].task,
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
        prompt: Prompt,
        preference: ModelPreference,
        request: _Request,
        *,
        save: Callable[[uuid.UUID, Selection, uuid.UUID | None], Awaitable[None]],
        task: TaskGuess = NO_GUESS,
    ) -> StartedAnswer:
        """save cevabın kimliğini, modelin seçimini ve kredi rezervini alıp cevabı kaydeder.

        task yeniden üretilen cevapta sorunun kayıtlı türüdür, yeni soruda yönlendirici söyler.
        """
        # Yer, krediye ve model'e dokunmadan önce ayrılır (ADR 0011).
        has_images = any(message.attached for message in prompt.messages)
        slot = self._producers.acquire(has_images=has_images)
        try:
            # Yalnızca yeni cevap üretecek istek sayılır. Tekrarlanan istek buraya gelmez.
            await self._limit.check(owner.person_id)
            # Yeniden üretilen cevapta soru yeni değildir, karar değişmez.
            if place.question_id is not None:
                task = await self._route(owner, tuple(without_images(prompt.messages)))
            reserved = await self._reserve(owner, preference, prompt, request.key, task)
            answer_id, estimate = reserved.answer_id, reserved.estimate
            try:
                # Hak en son düşer. Frende yer yoksa misafirin hakkı yanmaz.
                if isinstance(owner, Guest):
                    await self._allowance.use(owner, request.id, retry_of=request.retry_of)
                await self._history.mark_used(place.conversation_id, prompt)
                await save(answer_id, estimate.selection, reserved.reservation_id)
                completion = CompletionRequest(
                    answer_id=answer_id,
                    messages=prompt.messages,
                    summary=prompt.summary,
                    selection=estimate.selection,
                    max_output_tokens=min(estimate.max_output_tokens, GUEST_MAX_OUTPUT_TOKENS)
                    if isinstance(owner, Guest)
                    else estimate.max_output_tokens,
                    deadline_at=self._clock() + ANSWER_DEADLINE,
                    workspace_id=None if isinstance(owner, Guest) else owner.workspace_id,
                )
            except BaseException:
                # Cevap başlamadı, bu rezervi kapatacak bir olay çıkmayacak. İstek kesilince gelen
                # CancelledError da buraya düşer.
                self._credits.cancel(answer_id)
                raise
            # Bundan sonra rezerv iptal edilmez, cevabın olayı onu kapatır.
            stream = self._producers.start(slot, completion)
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
            reserved.is_shortened,
            estimate.web_search_off,
            stream,
        )

    async def _route(self, owner: Owner, history: Sequence[HistoryMessage]) -> TaskGuess:
        """Sorunun türü. Mesaj görsel istiyorsa hata verir, metin cevabı üretilmez."""
        if await self._credits.is_day_full(owner):
            # Mesaj birazdan rezervde reddedilecek. Yönlendirici de para harcadığı için sorulmaz.
            return NO_GUESS
        route = await self._router.route(history)
        if route.drawing is None:
            return route.task
        if isinstance(owner, Guest):
            raise MembershipRequiredError
        raise ImageRequestedError(route.drawing)

    async def _reserve(
        self,
        owner: Owner,
        preference: ModelPreference,
        prompt: Prompt,
        key: RequestKey,
        task: TaskGuess,
    ) -> _Reserved:
        """Tahmini alır ve billing'de yer ayırır. Kredi yetmezse cevabı kısaltıp bir kez daha dener.

        O da olmazsa CreditRefusedError verir.
        """
        is_guest = isinstance(owner, Guest)

        async def estimate(answer_id: uuid.UUID, max_cost: int | None = None) -> Estimate:
            return await self._model.estimate(
                answer_id,
                None if is_guest else preference,
                prompt.messages,
                max_output_tokens=GUEST_MAX_OUTPUT_TOKENS if is_guest else None,
                max_cost=max_cost,
                task=task,
                summary=prompt.summary,
            )

        answer_id = uuid.uuid4()
        full = await estimate(answer_id)
        try:
            try:
                return _Reserved(answer_id, full, await self._open(owner, answer_id, full))
            except CreditRefusedError as refused:
                if refused.available_cost == 0:
                    raise
                # Reddedilen kimlik iptal edildi, yeni istek yeni bir kimlik ister.
                answer_id = uuid.uuid4()
                try:
                    short = await estimate(answer_id, refused.available_cost)
                except CostLimitTooLowError:
                    raise refused from None
            is_shortened = short.max_output_tokens < full.max_output_tokens
            opened = await self._open(owner, answer_id, short)
            return _Reserved(answer_id, short, opened, is_shortened)
        except CreditRefusedError:
            # Krediyi aynı isteğin ilk hali almış olabilir. O zaman cevap onunkidir.
            await self._check_key(owner, key)
            raise

    async def _open(
        self, owner: Owner, answer_id: uuid.UUID, estimate: Estimate
    ) -> uuid.UUID | None:
        try:
            return await self._credits.reserve(owner, answer_id, estimate.cost)
        except BaseException:
            # billing yeri ayırmış ama cevabı yolda kaybolmuş olabilir.
            self._credits.cancel(answer_id)
            raise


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
