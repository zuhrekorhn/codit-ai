"""Mesaj göndermenin akışı. Veritabanı gerçek, model ve kredi bellek içi sahtedir."""

import asyncio
import uuid
from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from chat_service.adapters.answers import SqlAnswerRepository
from chat_service.adapters.conversations import SqlConversationRepository
from chat_service.adapters.data_keys import DataKeyCipher
from chat_service.adapters.messages import SqlMessageReader
from chat_service.application.answer_producer import (
    AnswerProducers,
    ProducerLimits,
    TooManyAnswersError,
)
from chat_service.application.answer_stream import AnswerEvent
from chat_service.application.read_messages import MessageNotFoundError, ReadMessages
from chat_service.application.send_message import (
    RequestKeyReusedError,
    RequestReplayedError,
    SendMessage,
    StartedAnswer,
)
from chat_service.domain.completion import (
    AnswerDone,
    AnswerFailed,
    CompletionRequest,
    ContextTooLongError,
    Estimate,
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
from chat_service.domain.history import Answer, HistoryMessage
from chat_service.ports.answer_limit import AnswerLimitError

pytestmark = pytest.mark.anyio
WORKSPACE, USER, MODEL = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
AUTO = ModelPreference("auto", None)
SELECTION = Selection("auto", None, MODEL, None, None, "none")
DONE = AnswerDone(MODEL, None, "stop", 12, 7, 0, 0, 300, 1500, None, None, 2, False, 840, "v1")


@dataclass
class FakeModel:
    """Her soruya text'i söyler. gate verilirse cevap o işaretlenene kadar bitmez."""

    text: str = "Merhaba"
    result: AnswerDone | AnswerFailed = DONE
    gate: asyncio.Event | None = None
    estimate_error: Exception | None = None
    estimates: list[ModelPreference] = field(default_factory=list)
    requests: list[CompletionRequest] = field(default_factory=list)

    async def estimate(
        self, answer_id: uuid.UUID, preference: ModelPreference, messages: Sequence[HistoryMessage]
    ) -> Estimate:
        self.estimates.append(preference)
        if self.estimate_error is not None:
            raise self.estimate_error
        return Estimate(900, 4096, SELECTION)

    async def cancel(self, answer_id: uuid.UUID) -> None:
        raise NotImplementedError

    async def complete(self, request: CompletionRequest) -> AsyncGenerator[AnswerEvent]:
        self.requests.append(request)
        yield TextChunk(self.text)
        if self.gate is not None:
            await self.gate.wait()
        yield self.result


@dataclass
class FakeCredits:
    reserved: dict[uuid.UUID, int] = field(default_factory=dict)
    cancelled: list[uuid.UUID | None] = field(default_factory=list)

    async def reserve(
        self, workspace_id: uuid.UUID, answer_id: uuid.UUID, estimated_cost: int
    ) -> uuid.UUID:
        reservation_id = uuid.uuid4()
        self.reserved[reservation_id] = estimated_cost
        return reservation_id

    async def cancel(self, reservation_id: uuid.UUID | None) -> None:
        self.cancelled.append(reservation_id)


@dataclass
class FakeAnswerLimit:
    """Kullanıcı başına allowed cevaba izin verir."""

    allowed: int = 100
    asked: list[uuid.UUID] = field(default_factory=list)

    async def check(self, user_id: uuid.UUID) -> None:
        self.asked.append(user_id)
        if self.asked.count(user_id) > self.allowed:
            raise AnswerLimitError(retry_after=42)


class App:
    def __init__(self, engine: AsyncEngine, cipher: DataKeyCipher) -> None:
        self.model = FakeModel()
        self.credits = FakeCredits()
        self.limit = FakeAnswerLimit()
        self.conversations = SqlConversationRepository(engine, cipher)
        answers = SqlAnswerRepository(engine, cipher)
        self.producers = AnswerProducers(self.model, answers, ProducerLimits(max_answers=2))
        read = ReadMessages(SqlMessageReader(engine, cipher))
        self.send = SendMessage(
            self.conversations,
            read,
            self.model,
            self.credits,
            self.limit,
            self.producers,
            lambda: NOW,
        )

    async def start(
        self,
        text: str = "Soru 1",
        key: RequestKey | None = None,
        preference: ModelPreference = AUTO,
    ) -> StartedAnswer:
        return await self.send.start_conversation(
            WORKSPACE, USER, _text(text), preference, key or _key()
        )

    async def add(
        self, conversation_id: uuid.UUID, text: str = "Soru 2", key: RequestKey | None = None
    ) -> StartedAnswer:
        return await self.send.add_message(
            WORKSPACE, USER, conversation_id, _text(text), key or _key()
        )

    async def regenerate(
        self, answer_id: uuid.UUID, key: RequestKey | None = None
    ) -> StartedAnswer:
        return await self.send.regenerate(WORKSPACE, USER, answer_id, key or _key())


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
    state = await app.conversations.load(WORKSPACE, started.conversation_id)
    assert (state.created_by, state.preference) == (USER, preference)
    assert state.turns[0].answers == (Answer(1, "completed", _text("Merhaba")),)
    request = app.model.requests[0]
    assert request.answer_id == started.answer_id
    assert request.deadline_at == datetime(2026, 12, 14, 9, 5, tzinfo=UTC)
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

    with pytest.raises(ConversationNotFoundError):
        await app.send.add_message(
            uuid.uuid4(), USER, started.conversation_id, _text("Soru"), _key()
        )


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
    state = await app.conversations.load(WORKSPACE, first.conversation_id)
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
        await app.send.regenerate(uuid.uuid4(), USER, first.answer_id, _key())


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
