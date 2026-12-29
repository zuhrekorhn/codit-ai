"""Mesaj göndermenin akışı. Veritabanı gerçek, model ve kredi bellek içi sahtedir."""

import asyncio
import uuid
from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.answers import SqlAnswerRepository
from chat_service.adapters.conversation_summaries import SqlConversationSummaries
from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.guest_settings import SqlGuestSettings
from chat_service.adapters.messages import SqlMessageReader
from chat_service.adapters.tables import conversation_summaries, conversations, outbox
from chat_service.application.answer_producer import (
    AnswerProducers,
    ProducerLimits,
    TooManyAnswersError,
)
from chat_service.application.answer_stream import AnswerEvent
from chat_service.application.load_images import LoadImages
from chat_service.application.prepare_summaries import PrepareSummaries
from chat_service.application.read_messages import MessageNotFoundError, ReadMessages
from chat_service.application.send_message import (
    ImageNotAvailableError,
    ImageRequestedError,
    MembershipRequiredError,
    RequestKeyReusedError,
    RequestReplayedError,
    SendMessage,
    StartedAnswer,
)
from chat_service.application.summarized_history import SummarizedHistory
from chat_service.domain import summary
from chat_service.domain.completion import (
    AnswerDone,
    AnswerFailed,
    AnswerSpending,
    CompletionRequest,
    ContextTooLongError,
    CostLimitTooLowError,
    Estimate,
    LoadedImage,
    TextChunk,
)
from chat_service.domain.content import Content, InvalidContentError, TextPart
from chat_service.domain.conversation import (
    AnswerInProgressError,
    CannotRegenerateError,
    ConversationNotFoundError,
    ModelPreference,
    RequestKey,
    Selection,
)
from chat_service.domain.history import ATTACHED_NOTE, Answer, AttachedImage, HistoryMessage
from chat_service.domain.moderation import (
    ALLOWED,
    UNAVAILABLE,
    ContentBlockedError,
    ModerationVerdict,
    SelfHarmBlockedError,
)
from chat_service.domain.owner import Guest, Member, Owner
from chat_service.domain.route import NO_GUESS, Route, TaskGuess
from chat_service.ports.answer_limit import AnswerLimitError
from chat_service.ports.content_cipher import Purpose
from chat_service.ports.credits import (
    CreditRefusedError,
    InsufficientCreditError,
    SpendingLimitedError,
)
from chat_service.ports.trial_allowance import TrialExhaustedError

pytestmark = pytest.mark.anyio
WORKSPACE, USER, MODEL = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
OWNER = Member(WORKSPACE, USER)
NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
AUTO = ModelPreference("auto", None)
SELECTION = Selection("auto", None, MODEL, None, None, "none")
TRIAL = Selection("trial", None, MODEL, None, None, "none")
GUEST = Guest(uuid.uuid4())
IMAGE = LoadedImage("image/png", b"PNG")
DONE = AnswerDone(MODEL, None, "stop", 12, 7, 0, 0, 300, 1500, None, None, 2, False, 840, "v1")


def _with(selection: Selection, task: TaskGuess) -> Selection:
    return replace(selection, task_type=task.task_type, classifier_version=task.classifier_version)


@dataclass
class FakeModel:
    """Her soruya text'i söyler. gate verilirse cevap o işaretlenene kadar bitmez."""

    text: str = "Merhaba"
    result: AnswerDone | AnswerFailed = DONE
    gate: asyncio.Event | None = None
    estimate_error: Exception | None = None
    estimates: list[ModelPreference | None] = field(default_factory=list)
    tasks: list[TaskGuess] = field(default_factory=list)
    earlier: list[tuple[str | None, ...]] = field(default_factory=list)
    rules_ignored: list[bool] = field(default_factory=list)
    summaries: list[str | None] = field(default_factory=list)
    # Tutar sınırı gelen tahminlerde istenen sınırlar ve o tutara sığan cevap.
    max_costs: list[int] = field(default_factory=list)
    short_output: int = 1_500
    requests: list[CompletionRequest] = field(default_factory=list)

    async def estimate(
        self,
        answer_id: uuid.UUID,
        preference: ModelPreference | None,
        messages: Sequence[HistoryMessage],
        *,
        max_output_tokens: int | None = None,
        max_cost: int | None = None,
        task: TaskGuess = NO_GUESS,
        summary: str | None = None,
        earlier_task_types: Sequence[str | None] = (),
        ignore_task_rules: bool = False,
    ) -> Estimate:
        self.estimates.append(preference)
        self.earlier.append(tuple(earlier_task_types))
        self.rules_ignored.append(ignore_task_rules)
        self.summaries.append(summary)
        self.tasks.append(task)
        if self.estimate_error is not None:
            raise self.estimate_error
        if max_cost is not None:
            self.max_costs.append(max_cost)
            # 200'ün altındaki tutar en kısa cevaba da yetmez.
            if max_cost < 200:
                raise CostLimitTooLowError
            return Estimate(max_cost, self.short_output, _with(SELECTION, task))
        output = 4096 if max_output_tokens is None else max_output_tokens
        selection = TRIAL if preference is None else SELECTION
        return Estimate(900, output, _with(selection, task))

    async def cancel(self, answer_id: uuid.UUID) -> None:
        raise NotImplementedError

    async def spending(self, answer_id: uuid.UUID) -> AnswerSpending | None:
        return None

    async def complete(self, request: CompletionRequest) -> AsyncGenerator[AnswerEvent]:
        self.requests.append(request)
        yield TextChunk(self.text)
        if self.gate is not None:
            await self.gate.wait()
        yield self.result


@dataclass
class FakeRouter:
    """drawing_text verilirse her mesaj görsel istiyor sayılır."""

    drawing_text: str | None = None
    task: TaskGuess = NO_GUESS
    asked: list[Sequence[HistoryMessage]] = field(default_factory=list)

    async def route(self, messages: Sequence[HistoryMessage]) -> Route:
        self.asked.append(messages)
        return Route(self.drawing_text, self.task)


@dataclass
class FakeModeration:
    """İçerik denetiminin yerine geçer. Varsayılanı serbest."""

    verdict: ModerationVerdict = ALLOWED
    asked: list[str] = field(default_factory=list)

    async def check(self, text: str) -> ModerationVerdict:
        self.asked.append(text)
        return self.verdict


@dataclass
class FakeCredits:
    """billing'in yerine geçer. Rezervler ve iptaller cevabın kimliğiyle tutulur."""

    # İsteklere sırayla verilecek hatalar. None isteği kabul eder, liste bitince hepsi kabul.
    refusals: list[BaseException | None] = field(default_factory=list)
    reserved: dict[uuid.UUID, int] = field(default_factory=dict)
    owners: list[Owner] = field(default_factory=list)
    cancelled: list[uuid.UUID] = field(default_factory=list)
    # Verilirse rezerv cevabı bu işaretlenene kadar gelmez.
    gate: asyncio.Event | None = None
    arrived: asyncio.Event = field(default_factory=asyncio.Event)
    is_full: bool = False

    async def is_day_full(self, owner: Owner) -> bool:
        return self.is_full

    async def reserve(
        self, owner: Owner, answer_id: uuid.UUID, estimated_cost: int
    ) -> uuid.UUID | None:
        self.owners.append(owner)
        refusal = self.refusals.pop(0) if self.refusals else None
        if refusal is not None:
            raise refusal
        self.reserved[answer_id] = estimated_cost
        self.arrived.set()
        if self.gate is not None:
            await self.gate.wait()
        return None if isinstance(owner, Guest) else uuid.uuid4()

    def cancel(self, answer_id: uuid.UUID) -> None:
        self.cancelled.append(answer_id)

    @property
    def open(self) -> set[uuid.UUID]:
        return set(self.reserved) - set(self.cancelled)


@dataclass
class FakeAnswerLimit:
    """Kullanıcı başına allowed cevaba izin verir."""

    allowed: int = 100
    asked: list[uuid.UUID] = field(default_factory=list)

    async def check(self, user_id: uuid.UUID) -> None:
        self.asked.append(user_id)
        if self.asked.count(user_id) > self.allowed:
            raise AnswerLimitError(retry_after=42)


@dataclass
class FakeAllowance:
    """account'un ücretsiz hak ucu. error verilirse hak yoktur."""

    error: Exception | None = None
    used: list[tuple[uuid.UUID, uuid.UUID, uuid.UUID | None]] = field(default_factory=list)

    async def use(self, guest: Guest, request_id: uuid.UUID, *, retry_of: uuid.UUID | None) -> None:
        if self.error is not None:
            raise self.error
        self.used.append((guest.trial_session_id, request_id, retry_of))


@dataclass
class FakeSummarizer:
    asked: list[tuple[uuid.UUID, int]] = field(default_factory=list)

    async def summarize(self, model_id: uuid.UUID, messages: Sequence[HistoryMessage]) -> str:
        self.asked.append((model_id, len(messages)))
        return f"{len(self.asked)}. özet"


class FakeFiles:
    """media-jobs'un yerine geçer. attachable mesaja eklenebilen görsellerdir."""

    def __init__(self) -> None:
        self.attachable: list[AttachedImage] = []
        self.error: Exception | None = None

    async def check(
        self, workspace_id: uuid.UUID, file_ids: Sequence[uuid.UUID]
    ) -> list[AttachedImage]:
        assert workspace_id == WORKSPACE
        if self.error is not None:
            raise self.error
        return [image for image in self.attachable if image.file_id in file_ids]

    async def read(self, workspace_id: uuid.UUID, file_id: uuid.UUID) -> LoadedImage | None:
        return IMAGE if workspace_id == WORKSPACE else None


class App:
    def __init__(
        self, engine: AsyncEngine, cipher: DataKeyCipher, *, summaries: bool = False
    ) -> None:
        self.model = FakeModel()
        self.router = FakeRouter()
        self.moderation = FakeModeration()
        self.files = FakeFiles()
        self.credits = FakeCredits()
        self.allowance = FakeAllowance()
        self.limit = FakeAnswerLimit()
        self.conversations = SqlConversationRepository(engine, cipher)
        answers = SqlAnswerRepository(engine, cipher)
        self.producers = AnswerProducers(
            self.model, answers, LoadImages(self.files), ProducerLimits(max_answers=2)
        )
        read = ReadMessages(SqlMessageReader(engine, cipher))
        self.summarizer = FakeSummarizer()
        stored = SqlConversationSummaries(engine, cipher)
        self.preparing = PrepareSummaries(stored, self.summarizer, self.credits)
        self.send = SendMessage(
            self.conversations,
            read,
            self.model,
            self.router,
            self.credits,
            self.allowance,
            self.limit,
            self.producers,
            SummarizedHistory(stored, self.preparing, enabled=summaries),
            self.files,
            self.moderation,
            SqlGuestSettings(engine),
            lambda: NOW,
        )

    async def start(
        self,
        text: str = "Soru 1",
        key: RequestKey | None = None,
        preference: ModelPreference = AUTO,
        owner: Owner = OWNER,
        images: Sequence[AttachedImage] = (),
    ) -> StartedAnswer:
        file_ids = [image.file_id for image in images]
        return await self.send.start_conversation(
            owner, _text(text) if text else (), preference, key or _key(), file_ids
        )

    async def add(
        self,
        conversation_id: uuid.UUID,
        text: str = "Soru 2",
        key: RequestKey | None = None,
        owner: Owner = OWNER,
    ) -> StartedAnswer:
        return await self.send.add_message(owner, conversation_id, _text(text), key or _key())

    async def regenerate(
        self, answer_id: uuid.UUID, key: RequestKey | None = None, owner: Owner = OWNER
    ) -> StartedAnswer:
        return await self.send.regenerate(owner, answer_id, key or _key())


@pytest.fixture
def app(engine: AsyncEngine, cipher: DataKeyCipher) -> App:
    return App(engine, cipher)


def _text(text: str) -> Content:
    return (TextPart(text),)


def _key(request_hash: str = "hash") -> RequestKey:
    return RequestKey(uuid.uuid4(), request_hash)


async def _read(started: StartedAnswer) -> list[AnswerEvent]:
    async with asyncio.timeout(10):
        return [event async for event in started.stream.events()]


async def test_ilk_mesaj_sohbeti_acar_ve_cevap_akar(app: App) -> None:
    preference = ModelPreference("manual", MODEL)

    started = await app.start(preference=preference)

    assert await _read(started) == [TextChunk("Merhaba"), DONE]
    assert (started.seq, started.model_id) == (1, MODEL)
    state = await app.conversations.load(OWNER, started.conversation_id)
    assert state.preference == preference
    assert state.turns[0].answers == (Answer(1, "completed", _text("Merhaba")),)
    request = app.model.requests[0]
    assert request.answer_id == started.answer_id
    assert request.deadline_at == datetime(2026, 12, 14, 9, 5, tzinfo=UTC)
    assert request.conversation_id == started.conversation_id
    assert list(app.credits.reserved.values()) == [900]


async def test_sonraki_mesaj_gecmisle_ve_sohbetin_tercihiyle_gider(app: App) -> None:
    preference = ModelPreference("manual", MODEL)
    first = await app.start(preference=preference)
    await _read(first)

    second = await app.add(first.conversation_id)
    await _read(second)

    assert second.seq == 2
    assert app.model.requests[1].messages == (
        HistoryMessage("user", _text("Soru 1")),
        HistoryMessage("assistant", _text("Merhaba")),
        HistoryMessage("user", _text("Soru 2")),
    )
    assert app.model.estimates == [preference, preference]


async def test_gecersiz_mesaj_modele_gitmez(app: App) -> None:
    with pytest.raises(InvalidContentError):
        await app.start("  ")

    assert app.model.estimates == []


async def test_tekrarlanan_istek_yeni_cevap_uretmez(app: App) -> None:
    key = _key()
    first = await app.start(key=key)
    await _read(first)

    with pytest.raises(RequestReplayedError) as caught:
        await app.start(key=key)

    assert caught.value.answer_id == first.answer_id
    assert len(app.model.requests) == 1


async def test_ayni_anahtar_farkli_istekle_kullanilamaz(app: App) -> None:
    key = _key()
    await _read(await app.start(key=key))

    with pytest.raises(RequestKeyReusedError):
        await app.start("Başka soru", key=RequestKey(key.key, "başka hash"))


async def test_ayni_anda_gelen_tekrar_rezervini_geri_verir(app: App) -> None:
    key = _key()

    results = await asyncio.gather(app.start(key=key), app.start(key=key), return_exceptions=True)

    (started,) = [result for result in results if isinstance(result, StartedAnswer)]
    (error,) = [result for result in results if isinstance(result, BaseException)]
    assert isinstance(error, RequestReplayedError)
    assert error.answer_id == started.answer_id
    await _read(started)
    # İki istek de kontrolü geçtiyse iki rezerv açılır, kaybedeninki iptal edilir.
    assert len(app.credits.reserved) - len(app.credits.cancelled) == 1


async def test_cevap_akarken_yeni_mesaj_kabul_edilmez(app: App) -> None:
    app.model.gate = asyncio.Event()
    key = _key()
    first = await app.start(key=key)

    with pytest.raises(AnswerInProgressError) as caught:
        await app.add(first.conversation_id)
    assert caught.value.answer_id == first.answer_id
    assert len(app.credits.reserved) == 1

    app.model.gate.set()
    await _read(first)


async def test_baska_alanin_sohbetine_mesaj_yazilamaz(app: App) -> None:
    started = await app.start()
    await _read(started)

    other = Member(uuid.uuid4(), USER)
    with pytest.raises(ConversationNotFoundError):
        await app.send.add_message(other, started.conversation_id, _text("Soru"), _key())


async def test_sinir_doluysa_tahmin_de_rezerv_de_istenmez(app: App) -> None:
    slots = [app.producers.acquire(), app.producers.acquire()]

    with pytest.raises(TooManyAnswersError):
        await app.start()

    assert (app.model.estimates, app.credits.reserved) == ([], {})
    for slot in slots:
        slot.release()
    await _read(await app.start())


async def test_baslamayan_cevap_yerini_geri_verir(app: App) -> None:
    key = _key()
    app.model.estimate_error = ContextTooLongError()
    for _ in range(3):
        with pytest.raises(ContextTooLongError):
            await app.start(key=key)
    assert app.credits.reserved == {}

    # Hata hiçbir satır bırakmadı, aynı anahtarla yeniden denenebilir.
    app.model.estimate_error = None
    await _read(await app.start(key=key))


async def test_yeniden_uretilen_cevap_ayni_siranin_yeni_surumudur(app: App) -> None:
    preference = ModelPreference("manual", MODEL)
    first = await app.start(preference=preference)
    await _read(first)
    second = await app.add(first.conversation_id)
    await _read(second)
    app.model.text = "Selam"

    again = await app.regenerate(second.answer_id)

    assert await _read(again) == [TextChunk("Selam"), DONE]
    assert (again.conversation_id, again.question_id) == (first.conversation_id, None)
    assert (again.seq, again.variant) == (2, 2)
    state = await app.conversations.load(OWNER, first.conversation_id)
    assert state.turns[1].answers == (
        Answer(1, "completed", _text("Merhaba")),
        Answer(2, "completed", _text("Selam")),
    )
    # Model ikinci sorunun önceki cevabını görmez.
    assert app.model.requests[2].messages == (
        HistoryMessage("user", _text("Soru 1")),
        HistoryMessage("assistant", _text("Merhaba")),
        HistoryMessage("user", _text("Soru 2")),
    )
    assert app.model.estimates[2] == preference
    assert len(app.credits.reserved) == 3


async def test_eski_surumden_de_yeniden_uretilebilir(app: App) -> None:
    first = await app.start()
    await _read(first)
    await _read(await app.regenerate(first.answer_id))

    third = await app.regenerate(first.answer_id)

    await _read(third)
    assert (third.seq, third.variant) == (1, 3)


async def test_hata_veren_surum_guncel_cevabi_degistirmez(app: App) -> None:
    first = await app.start()
    await _read(first)
    app.model.result = AnswerFailed.without_usage(MODEL, "provider_error")
    await _read(await app.regenerate(first.answer_id))
    app.model.result = DONE

    await _read(await app.add(first.conversation_id))

    assert app.model.requests[2].messages == (
        HistoryMessage("user", _text("Soru 1")),
        HistoryMessage("assistant", _text("Merhaba")),
        HistoryMessage("user", _text("Soru 2")),
    )


async def test_yalnizca_son_siranin_cevabi_yeniden_uretilir(app: App) -> None:
    first = await app.start()
    await _read(first)
    second = await app.add(first.conversation_id)
    await _read(second)
    assert second.question_id is not None

    for message_id in (first.answer_id, second.question_id):
        with pytest.raises(CannotRegenerateError) as caught:
            await app.regenerate(message_id)
        assert caught.value.message_id == message_id

    assert (len(app.model.estimates), len(app.credits.reserved)) == (2, 2)


async def test_cevap_akarken_yeniden_uretilemez(app: App) -> None:
    app.model.gate = asyncio.Event()
    first = await app.start()

    with pytest.raises(AnswerInProgressError) as caught:
        await app.regenerate(first.answer_id)

    assert caught.value.answer_id == first.answer_id
    assert (len(app.model.estimates), len(app.credits.reserved)) == (1, 1)
    app.model.gate.set()
    await _read(first)


async def test_baska_alanin_cevabi_yeniden_uretilemez(app: App) -> None:
    first = await app.start()
    await _read(first)

    with pytest.raises(MessageNotFoundError):
        await app.send.regenerate(Member(uuid.uuid4(), uuid.uuid4()), first.answer_id, _key())


async def test_tekrarlanan_yeniden_uretme_ikinci_cevap_uretmez(app: App) -> None:
    first, key = await app.start(), _key()
    await _read(first)
    again = await app.regenerate(first.answer_id, key)
    await _read(again)
    # Sohbet ilerlese de tekrarlanan istek ilk sonucunu alır.
    await _read(await app.add(first.conversation_id))

    with pytest.raises(RequestReplayedError) as caught:
        await app.regenerate(first.answer_id, key)

    assert caught.value.answer_id == again.answer_id
    assert len(app.model.requests) == 3


async def test_ayni_anda_gelen_iki_yeniden_uretmeden_biri_kabul_edilir(app: App) -> None:
    first = await app.start()
    await _read(first)
    app.model.gate = asyncio.Event()

    results = await asyncio.gather(
        app.regenerate(first.answer_id), app.regenerate(first.answer_id), return_exceptions=True
    )

    (started,) = [result for result in results if isinstance(result, StartedAnswer)]
    (error,) = [result for result in results if isinstance(result, BaseException)]
    assert isinstance(error, AnswerInProgressError)
    assert error.answer_id == started.answer_id
    assert len(app.credits.reserved) - len(app.credits.cancelled) == 2
    app.model.gate.set()
    await _read(started)


async def test_uc_istek_turu_de_ayni_sinirdan_duser(app: App) -> None:
    first = await app.start()
    await _read(first)
    second = await app.add(first.conversation_id)
    await _read(second)
    await _read(await app.regenerate(second.answer_id))

    assert app.limit.asked == [USER, USER, USER]


async def test_sinir_asilinca_modele_gidilmez_ve_yer_bos_kalir(app: App) -> None:
    app.limit.allowed = 0

    # Üretici en fazla iki cevaba yer verir. Yer geri verilmeseydi üçüncüsü başka hata alırdı.
    for _ in range(3):
        with pytest.raises(AnswerLimitError) as caught:
            await app.start()

    assert caught.value.retry_after == 42
    assert (app.model.estimates, app.credits.reserved) == ([], {})


async def test_tekrarlanan_istek_sayilmaz(app: App) -> None:
    key = _key()
    await _read(await app.start(key=key))

    with pytest.raises(RequestReplayedError):
        await app.start(key=key)

    assert app.limit.asked == [USER]


async def test_hic_yer_yoksa_kullanicinin_hakki_dusmez(app: App) -> None:
    app.model.gate = asyncio.Event()
    running = [await app.start(), await app.start()]

    with pytest.raises(TooManyAnswersError):
        await app.start()

    assert app.limit.asked == [USER, USER]
    app.model.gate.set()
    for started in running:
        await _read(started)


async def test_misafirin_modelini_deneme_kurali_secer_ve_hakki_duser(app: App) -> None:
    started = await app.start(owner=GUEST)
    await _read(started)

    assert app.model.estimates == [None]
    # Misafirin cevabı en fazla 1.000 token'dır, model 4.096 dese de.
    assert app.model.requests[0].max_output_tokens == 1_000
    assert app.allowance.used == [(GUEST.trial_session_id, started.question_id, None)]
    # Misafirin kredisi yok ama mesajı günlük frenden geçer.
    assert app.credits.owners == [GUEST]
    assert app.credits.open == {started.answer_id}
    state = await app.conversations.load(GUEST, started.conversation_id)
    assert state.preference == AUTO


async def test_hakki_biten_misafirin_mesaji_kaydedilmez(app: App) -> None:
    app.allowance.error = TrialExhaustedError()
    key = _key()

    with pytest.raises(TrialExhaustedError):
        await app.start(owner=GUEST, key=key)

    assert await app.conversations.find_request(GUEST, key.key) is None
    assert app.model.requests == []
    assert len(app.credits.reserved) == 1
    assert app.credits.open == set()
    # Cevabın yeri geri verildi, sıradaki istekler bekletilmez.
    app.allowance.error = None
    await _read(await app.start(owner=GUEST))
    await _read(await app.start(owner=GUEST))


async def test_misafirin_tekrarlanan_istegi_ayni_kimligi_tasir(app: App) -> None:
    """Hak düştükten sonra kopan istek yeniden gelince account onu tanımalı."""
    key = _key()
    results = await asyncio.gather(
        app.start(owner=GUEST, key=key), app.start(owner=GUEST, key=key), return_exceptions=True
    )

    started = [result for result in results if isinstance(result, StartedAnswer)]
    assert len(started) == 1
    assert {request_id for _, request_id, _ in app.allowance.used} == {started[0].question_id}
    await _read(started[0])


async def test_misafirin_uzun_mesaji_hak_dusurmeden_reddedilir(app: App) -> None:
    with pytest.raises(InvalidContentError):
        await app.start("a" * 4_001, owner=GUEST)

    assert app.allowance.used == []
    await _read(await app.start("a" * 4_001))


async def test_misafir_hata_veren_cevabi_ilk_sorusuyla_yeniden_ister(app: App) -> None:
    app.model.result = AnswerFailed.without_usage(MODEL, "provider_error")
    first = await app.start(owner=GUEST)
    await _read(first)
    second = await app.regenerate(first.answer_id, owner=GUEST)
    await _read(second)
    app.model.result = DONE
    third = await app.regenerate(second.answer_id, owner=GUEST)
    await _read(third)

    retries = [retry_of for _, _, retry_of in app.allowance.used]
    assert retries == [None, first.question_id, first.question_id]
    assert len({request_id for _, request_id, _ in app.allowance.used}) == 3
    # Son cevap geldi, artık yeniden istenemez.
    with pytest.raises(CannotRegenerateError):
        await app.regenerate(third.answer_id, owner=GUEST)


async def test_misafir_ertesi_gun_ayni_sohbete_yazabilir(app: App) -> None:
    first = await app.start(owner=GUEST)
    await _read(first)
    second = await app.add(first.conversation_id, owner=GUEST)
    await _read(second)

    assert [message.role for message in app.model.requests[1].messages] == [
        "user",
        "assistant",
        "user",
    ]


async def test_kredi_yetmezse_cevap_kisalir(app: App) -> None:
    app.credits.refusals = [InsufficientCreditError(300)]

    started = await app.start()
    await _read(started)

    assert app.model.max_costs == [300]
    assert started.is_shortened
    assert app.model.requests[0].max_output_tokens == 1_500
    # Reddedilen kimlik iptal edilir, kısa cevap yeni bir kimlikle istenir.
    assert app.credits.reserved == {started.answer_id: 300}
    assert len(app.credits.cancelled) == 1
    assert started.answer_id not in app.credits.cancelled


async def test_kredi_tam_cevaba_yetiyorsa_kisaltilmis_sayilmaz(app: App) -> None:
    started = await app.start()
    await _read(started)

    assert not started.is_shortened

    # Yalnızca pahalı yedek model çıkınca tutar sığabilir. Cevabın uzunluğu o zaman değişmez.
    app.credits.refusals = [InsufficientCreditError(300)]
    app.model.short_output = 4_096
    same_length = await app.add(started.conversation_id)
    await _read(same_length)
    assert not same_length.is_shortened


@pytest.mark.parametrize(("available", "asked"), [(0, []), (199, [199])])
async def test_kisa_cevaba_da_yetmeyen_kredide_modele_gidilmez(
    app: App, available: int, asked: list[int]
) -> None:
    key = _key()
    # Üretici iki cevaba yer verir. Yer geri verilmeseydi üçüncüsü başka hata alırdı.
    for _ in range(3):
        app.credits.refusals = [InsufficientCreditError(available)]
        with pytest.raises(InsufficientCreditError):
            await app.start(key=key)

    assert app.model.max_costs == asked * 3
    assert app.model.requests == []
    assert app.credits.open == set()
    assert await app.conversations.find_request(OWNER, key.key) is None


async def test_ikinci_ret_kullaniciya_doner(app: App) -> None:
    app.credits.refusals = [InsufficientCreditError(300), InsufficientCreditError(250)]

    with pytest.raises(InsufficientCreditError) as caught:
        await app.start()

    # Üçüncü kez denenmez, yoksa kredi başka cevaplarla azaldıkça döngü sürerdi.
    assert caught.value.available_cost == 250
    assert app.model.max_costs == [300]
    assert len(app.credits.cancelled) == 2


async def test_billing_cevap_vermezse_yer_yine_de_iptal_edilir(app: App) -> None:
    app.credits.refusals = [RuntimeError("cevap yolda kayboldu")]

    with pytest.raises(RuntimeError):
        await app.start()

    assert len(app.credits.cancelled) == 1
    assert app.model.requests == []


async def test_rezerv_beklerken_kesilen_istek_yerini_geri_verir(app: App) -> None:
    app.credits.gate = asyncio.Event()
    request = asyncio.create_task(app.start())
    await app.credits.arrived.wait()

    request.cancel()
    with pytest.raises(asyncio.CancelledError):
        await request

    assert app.credits.open == set()


async def test_baslayan_cevabin_yeri_iptal_edilmez(app: App) -> None:
    app.model.result = AnswerFailed.without_usage(MODEL, "provider_error")

    started = await app.start()
    await _read(started)

    # Hata veren cevabın rezervini billing olaydan kapatır.
    assert app.credits.open == {started.answer_id}


async def test_krediyi_ayni_istegin_ilk_hali_aldiysa_onun_cevabi_doner(app: App) -> None:
    key = _key()
    first: list[StartedAnswer] = []
    refused = InsufficientCreditError(0)

    class SameRequestWins(FakeCredits):
        async def reserve(
            self, owner: Owner, answer_id: uuid.UUID, estimated_cost: int
        ) -> uuid.UUID | None:
            if not first:
                # İlk istek tam bu sırada kaydedilir ve kredinin tamamını alır.
                app.send._credits = FakeCredits()
                first.append(await app.start(key=key))
                raise refused
            return await super().reserve(owner, answer_id, estimated_cost)

    app.send._credits = SameRequestWins()
    with pytest.raises(RequestReplayedError) as caught:
        await app.start(key=key)

    assert caught.value.answer_id == first[0].answer_id
    await _read(first[0])


async def test_fren_doluyken_misafirin_hakki_yanmaz(app: App) -> None:
    app.credits.refusals = [CreditRefusedError()]

    with pytest.raises(CreditRefusedError):
        await app.start(owner=GUEST)

    assert app.allowance.used == []
    assert app.model.requests == []


async def test_kayit_beklerken_kesilen_istek_yerini_geri_verir(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    saving = asyncio.Event()

    async def never_saves(*_: object) -> None:
        saving.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(app.conversations, "start", never_saves)
    request = asyncio.create_task(app.start())
    await saving.wait()
    assert len(app.credits.open) == 1

    request.cancel()
    with pytest.raises(asyncio.CancelledError):
        await request

    assert app.credits.open == set()


async def test_gunluk_sinir_doluysa_yonlendiriciye_sorulmaz(app: App) -> None:
    app.router.drawing_text = "Kısa saçlı bir kız"
    app.credits.is_full = True
    app.credits.refusals = [SpendingLimitedError("daily_spending_limit_reached")]

    with pytest.raises(SpendingLimitedError) as refused:
        await app.start("Bir kız çiz")

    assert refused.value.code == "daily_spending_limit_reached"
    assert app.router.asked == []
    assert app.model.requests == []


async def test_gorsel_isteyen_mesajda_metin_cevabi_uretilmez(app: App) -> None:
    app.router.drawing_text = "Kısa saçlı bir kız"

    # Yer geri verilmeseydi üçüncü istek iki cevaplık sınıra takılırdı.
    for _ in range(3):
        with pytest.raises(ImageRequestedError) as wanted:
            await app.start("Bir kız çiz")

    assert wanted.value.drawing == "Kısa saçlı bir kız"
    assert app.router.asked[0] == (HistoryMessage("user", _text("Bir kız çiz")),)
    assert (app.model.estimates, app.credits.reserved) == ([], {})
    assert len(app.limit.asked) == 3


async def test_gorsel_isteyen_misafirin_hakki_dusmez(app: App) -> None:
    app.router.drawing_text = "Kısa saçlı bir kız"

    with pytest.raises(MembershipRequiredError):
        await app.start("Bir kız çiz", owner=GUEST)

    assert (app.allowance.used, app.credits.reserved) == ([], {})


async def test_yeniden_uretilen_cevapta_karar_yeniden_verilmez(app: App) -> None:
    first = await app.start()
    await _read(first)
    app.router.drawing_text = "Kısa saçlı bir kız"

    await _read(await app.regenerate(first.answer_id))

    assert len(app.router.asked) == 1


CODING = TaskGuess("coding", "llm-v1/gpt-6-luna/low")


async def test_sorunun_turu_cevapla_kaydedilir_ve_yeniden_uretilen_cevap_onu_devralir(
    app: App,
) -> None:
    app.router.task = CODING
    first = await app.start()
    await _read(first)
    app.router.task = TaskGuess("math", "llm-v2")

    await _read(await app.regenerate(first.answer_id))

    assert app.model.tasks == [CODING, CODING]
    assert app.model.requests[0].selection.task_type == "coding"
    state = await app.conversations.load(OWNER, first.conversation_id)
    assert [answer.task for answer in state.turns[0].answers] == [CODING, CODING]


async def test_kisalan_cevap_da_turunu_tasir(app: App) -> None:
    app.router.task = CODING
    app.credits.refusals = [InsufficientCreditError(300)]

    await _read(await app.start())

    assert app.model.tasks == [CODING, CODING]


async def test_onceki_sorularin_turleri_sirayla_gider(app: App) -> None:
    first = await app.start()
    await _read(first)
    app.router.task = CODING
    await _read(await app.add(first.conversation_id))
    app.router.task = TaskGuess("math", "llm-v2")

    await _read(await app.add(first.conversation_id))

    # Kendi türü ayrı gider, listede yalnızca öncekiler vardır.
    assert app.model.earlier == [(), (None,), (None, "coding")]
    assert app.model.tasks[-1].task_type == "math"


async def test_yeniden_uretilen_cevapta_tur_kurallari_atlanir(app: App) -> None:
    first = await app.start()
    await _read(first)

    await _read(await app.regenerate(first.answer_id))

    assert app.model.rules_ignored == [False, True]


async def test_kredi_yetmeyip_yeniden_sorulunca_turler_yine_gider(app: App) -> None:
    app.router.task = CODING
    first = await app.start()
    await _read(first)
    app.credits.refusals = [InsufficientCreditError(300)]

    await _read(await app.add(first.conversation_id))

    assert app.model.earlier == [(), ("coding",), ("coding",)]


# Uzun sohbetin özeti


async def _long_chat(app: App, engine: AsyncEngine, cipher: DataKeyCipher) -> uuid.UUID:
    """Eski sırası uzun, özeti hazır bekleyen sohbet."""
    first = await app.start("a" * 100_000)
    await _read(first)
    row_id = uuid.uuid4()
    value = cipher.encrypt(Purpose.SUMMARY, row_id, "Logo yeşil.".encode())
    async with engine.begin() as connection:
        await connection.execute(
            insert(conversation_summaries).values(
                id=row_id,
                conversation_id=first.conversation_id,
                from_seq=1,
                to_seq=1,
                body_encrypted=value.ciphertext,
                key_id=value.key_id,
            )
        )
    return first.conversation_id


async def _is_used(engine: AsyncEngine) -> bool:
    async with engine.connect() as connection:
        query = select(conversation_summaries.c.activated_at)
        return (await connection.execute(query)).scalar_one() is not None


async def test_sohbet_dolunca_eski_bolumun_yerine_ozeti_gider(
    engine: AsyncEngine, cipher: DataKeyCipher, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = App(engine, cipher, summaries=True)
    conversation_id = await _long_chat(app, engine, cipher)

    await _read(await app.add(conversation_id))
    assert (app.model.requests[-1].summary, len(app.model.requests[-1].messages)) == (None, 3)
    assert not await _is_used(engine)

    monkeypatch.setattr(summary, "USE_AT_BYTES", 90_000)
    await _read(await app.add(conversation_id, "Soru 3"))
    request = app.model.requests[-1]
    assert request.summary is not None
    assert request.summary.startswith("Logo yeşil.")
    # Tahmin de aynı özetle yapılır.
    assert app.model.summaries[-1] == request.summary
    assert [message.content for message in request.messages] == [
        _text("Soru 2"),
        _text("Merhaba"),
        _text("Soru 3"),
    ]
    assert await _is_used(engine)


async def test_reddedilen_mesaj_ozeti_kullanilmis_saydirmaz(
    engine: AsyncEngine, cipher: DataKeyCipher, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = App(engine, cipher, summaries=True)
    conversation_id = await _long_chat(app, engine, cipher)
    monkeypatch.setattr(summary, "USE_AT_BYTES", 90_000)
    app.credits.refusals = [InsufficientCreditError(0)]

    with pytest.raises(InsufficientCreditError):
        await app.add(conversation_id)

    assert not await _is_used(engine)


async def test_ayar_kapaliyken_hazir_ozet_de_kullanilmaz(
    app: App, engine: AsyncEngine, cipher: DataKeyCipher, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(summary, "USE_AT_BYTES", 90_000)
    conversation_id = await _long_chat(app, engine, cipher)

    await _read(await app.add(conversation_id))

    assert (app.model.requests[-1].summary, len(app.model.requests[-1].messages)) == (None, 3)


async def test_uzayan_sohbetin_ozeti_arka_planda_hazirlanir(
    engine: AsyncEngine, cipher: DataKeyCipher, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(summary, "PREPARE_AT_BYTES", 90_000)
    monkeypatch.setattr(summary, "RECENT_BYTES", 5)
    app = App(engine, cipher, summaries=True)
    first = await app.start("a" * 100_000)
    await _read(first)

    await _read(await app.add(first.conversation_id))
    await app.preparing.wait()
    # Sohbetin tek eski sırası var ve en son sıra özetlenmez.
    assert app.summarizer.asked == []

    await _read(await app.add(first.conversation_id, "Soru 3"))
    await app.preparing.wait()
    assert app.summarizer.asked == [(MODEL, 2)]
    # Sessiz hazırlık, sohbet dolana kadar kullanılmaz.
    assert not await _is_used(engine)

    monkeypatch.setattr(summary, "USE_AT_BYTES", 90_000)
    await _read(await app.add(first.conversation_id, "Soru 4"))
    sent = app.model.requests[-1].summary
    assert sent is not None
    assert sent.startswith("1. özet")


async def test_ayar_kapaliyken_ozet_cikarilmaz(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(summary, "PREPARE_AT_BYTES", 1)
    monkeypatch.setattr(summary, "RECENT_BYTES", 1)
    monkeypatch.setattr(summary, "SECTION_BYTES", 1)
    first = await app.start()
    await _read(first)
    for text in ("Soru 2", "Soru 3"):
        await _read(await app.add(first.conversation_id, text))
    await app.preparing.wait()

    assert app.summarizer.asked == []


def _photos(count: int = 1) -> list[AttachedImage]:
    return [AttachedImage(uuid.uuid4(), 640, 480) for _ in range(count)]


async def _files_attached(engine: AsyncEngine) -> list[dict[str, Any]]:
    query = select(outbox.c.payload).where(outbox.c.event_type == "conversation.files_attached")
    async with engine.connect() as connection:
        return list((await connection.execute(query)).scalars())


async def test_eklenen_gorseller_kaydedilir_ve_modele_gider(app: App, engine: AsyncEngine) -> None:
    first, second = app.files.attachable = _photos(2)

    # media-jobs'un cevabındaki sıra değil, kullanıcının sırası korunur.
    started = await app.start("Bunlar ne?", images=[second, first])
    await _read(started)

    state = await app.conversations.load(OWNER, started.conversation_id)
    assert state.turns[0].attached == (second, first)
    (request,) = app.model.requests
    assert request.images == {first.file_id: IMAGE, second.file_id: IMAGE}
    assert await _files_attached(engine) == [
        {
            "conversation_id": str(started.conversation_id),
            "workspace_id": str(WORKSPACE),
            "file_ids": [str(second.file_id), str(first.file_id)],
        }
    ]


async def test_yalnizca_gorsel_gonderilebilir_ve_siniflandiriciya_sorulmaz(app: App) -> None:
    app.files.attachable = _photos()

    await _read(await app.start("", images=app.files.attachable))

    assert app.router.asked == []
    (request,) = app.model.requests
    assert request.messages == (HistoryMessage("user", (), tuple(app.files.attachable)),)


async def test_eklenemeyen_gorsel_hicbir_sey_kaydetmeden_reddedilir(
    app: App, engine: AsyncEngine
) -> None:
    app.files.attachable = _photos()

    with pytest.raises(ImageNotAvailableError):
        await app.start(images=[*app.files.attachable, *_photos()])

    assert (app.credits.reserved, app.limit.asked) == ({}, [])
    assert await _files_attached(engine) == []


async def test_gorselleri_ayni_istegin_ilk_hali_bagladiysa_onun_cevabi_doner(app: App) -> None:
    app.files.attachable = images = _photos()
    key = _key()
    first = await app.start(images=images, key=key)
    await _read(first)
    app.files.attachable = []

    with pytest.raises(RequestReplayedError) as replayed:
        await app.start(images=images, key=key)

    assert replayed.value.answer_id == first.answer_id


async def test_gorselli_mesajda_cizim_yapilmaz(app: App) -> None:
    app.router.drawing_text = "Karikatür"
    app.files.attachable = _photos()

    started = await app.start("Bunu karikatür yap", images=app.files.attachable)

    assert await _read(started) == [TextChunk("Merhaba"), DONE]
    # Sınıflandırıcı görselin kendisini değil notunu görür.
    note = TextPart(f"\n\n{ATTACHED_NOTE}")
    assert app.router.asked == [(HistoryMessage("user", (*_text("Bunu karikatür yap"), note)),)]


async def test_yeniden_uretilen_cevapta_gorsel_de_gider(app: App) -> None:
    app.files.attachable = images = _photos()
    first = await app.start(images=images)
    await _read(first)

    await _read(await app.regenerate(first.answer_id))

    assert app.model.requests[1].messages[-1].attached == tuple(images)


# İçerik denetimi (#368). Çağrı kredi ayrılmadan ve hiçbir satır yazılmadan önce yapılır.
BLOCKED = ModerationVerdict(is_allowed=False, topic="hate", is_unavailable=False)
BLOCKED_SELF_HARM = ModerationVerdict(is_allowed=False, topic="self_harm", is_unavailable=False)


async def test_denetime_takilan_istek_hicbir_sey_birakmadan_reddedilir(
    app: App, engine: AsyncEngine
) -> None:
    app.moderation.verdict = BLOCKED

    with pytest.raises(ContentBlockedError):
        await app.start(text="Engellenecek bir şey")

    # Kredi ayrılmadı, sohbet açılmadı, modele gidilmedi.
    assert app.credits.reserved == {}
    assert app.model.requests == []
    async with engine.connect() as connection:
        rows = (await connection.execute(select(conversations))).all()
    assert rows == []


async def test_kendine_zarar_konusunda_ayri_hata_doner(app: App) -> None:
    """Arayüz yardım bilgisini bu koda bakarak gösteriyor."""
    app.moderation.verdict = BLOCKED_SELF_HARM

    with pytest.raises(SelfHarmBlockedError):
        await app.start()


async def test_denetime_yalnizca_son_soru_gider(app: App) -> None:
    """Geçmiş gönderildiği anda denetlendi, her mesajda yeniden göndermek gecikmeyi büyütürdü."""
    started = await app.start(text="Birinci soru")
    await _read(started)

    await _read(await app.add(started.conversation_id, text="İkinci soru"))

    assert app.moderation.asked == ["Birinci soru", "İkinci soru"]


async def test_yeniden_uretmede_de_denetim_calisir(app: App) -> None:
    """Aynı metin modele yine gidiyor, denetimi atlamak kapıyı açık bırakırdı."""
    first = await app.start(text="Soru")
    await _read(first)
    app.moderation.verdict = BLOCKED

    with pytest.raises(ContentBlockedError):
        await app.regenerate(first.answer_id)


async def test_denetim_cevap_vermezse_metin_gecer(app: App) -> None:
    app.moderation.verdict = UNAVAILABLE

    assert await _read(await app.start()) == [TextChunk("Merhaba"), DONE]


async def test_engellenen_misafirin_ucretsiz_hakki_yanmaz(app: App) -> None:
    app.moderation.verdict = BLOCKED

    with pytest.raises(ContentBlockedError):
        await app.start(owner=GUEST)

    assert app.allowance.used == []
