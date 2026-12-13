"""Cevabın istekten bağımsız üretilmesi. model ve veritabanı bellek içi sahtelerle taklit edilir."""

import asyncio
import contextlib
import uuid
from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

import pytest

from chat_service.application.answer_producer import (
    AnswerProducers,
    ProducerLimits,
    TooManyAnswersError,
)
from chat_service.application.answer_stream import AnswerEvent, AnswerStream
from chat_service.domain.completion import (
    AnswerDone,
    AnswerFailed,
    CompletionRequest,
    Estimate,
    TextChunk,
)
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import ModelPreference, Selection
from chat_service.domain.history import HistoryMessage
from chat_service.ports.answers import StorageUnavailableError

pytestmark = pytest.mark.anyio
ANSWER, MODEL = uuid.uuid4(), uuid.uuid4()
REQUEST = CompletionRequest(
    ANSWER,
    (HistoryMessage("user", (TextPart("Merhaba"),)),),
    Selection("auto", None, MODEL, None, None, "none"),
    4096,
    datetime(2026, 12, 14, 9, 5, tzinfo=UTC),
)
DONE = AnswerDone(MODEL, None, "stop", 12, 7, 0, 0, 300, 1500, None, None, 2, False, 840)
INTERRUPTED = AnswerFailed.without_usage(MODEL, "interrupted")
TIMED_OUT = AnswerFailed.without_usage(MODEL, "timeout")
FAST = ProducerLimits(save_retry_delay=0, shutdown_grace=0.05, shutdown_save=1)


class FakeModel:
    """Verilen olayları sırayla gönderir. Event görürse işaretlenmesini bekler, hatayı fırlatır."""

    def __init__(
        self,
        *script: AnswerEvent | asyncio.Event | Exception,
        close: asyncio.Event | Exception | None = None,
    ) -> None:
        self._script = script
        # Bağlantının kapanması: bekler ya da hata verir.
        self._close = close
        self.closing = asyncio.Event()

    async def estimate(
        self, answer_id: uuid.UUID, preference: ModelPreference, messages: Sequence[HistoryMessage]
    ) -> Estimate:
        raise NotImplementedError

    async def complete(self, request: CompletionRequest) -> AsyncGenerator[AnswerEvent]:
        try:
            for step in self._script:
                if isinstance(step, asyncio.Event):
                    await step.wait()
                elif isinstance(step, Exception):
                    raise step
                else:
                    yield step
        finally:
            self.closing.set()
            if isinstance(self._close, asyncio.Event):
                await self._close.wait()
            elif self._close is not None:
                raise self._close


@dataclass
class InMemoryAnswers:
    """Cevabın son hali. failures kadar yazma veritabanına ulaşamaz."""

    failures: int = 0
    error: Exception = field(default_factory=lambda: StorageUnavailableError("yok"))
    status: str = "pending"
    result: AnswerDone | AnswerFailed | None = None
    text: str = ""
    saved: asyncio.Event = field(default_factory=asyncio.Event)
    streaming_error: Exception | None = None
    # Bu kadar yazma hiç cevap vermeyen bir veritabanına denk gelir.
    hanging: int = 0

    async def start_streaming(self, answer_id: uuid.UUID) -> None:
        await self._hang()
        if self.streaming_error is not None:
            raise self.streaming_error
        self.status = "streaming"

    async def complete(self, answer_id: uuid.UUID, result: AnswerDone, text: str) -> bool:
        await self._hang()
        return self._close("completed", result, text)

    async def fail(self, answer_id: uuid.UUID, result: AnswerFailed) -> bool:
        await self._hang()
        return self._close("failed", result, "")

    async def _hang(self) -> None:
        if self.hanging > 0:
            self.hanging -= 1
            await asyncio.Event().wait()

    def _close(self, status: str, result: AnswerDone | AnswerFailed, text: str) -> bool:
        if self.failures > 0:
            self.failures -= 1
            raise self.error
        if self.result is not None:
            return False
        self.status, self.result, self.text = status, result, text
        self.saved.set()
        return True


def _producers(
    model: FakeModel, answers: InMemoryAnswers, limits: ProducerLimits = FAST
) -> AnswerProducers:
    return AnswerProducers(model, answers, limits)


def _start(producers: AnswerProducers) -> AnswerStream:
    return producers.start(producers.acquire(), REQUEST)


async def _read(stream: AnswerStream) -> list[AnswerEvent]:
    async with asyncio.timeout(5):
        return [event async for event in stream.events()]


async def test_cevap_akar_ve_kaydedilir() -> None:
    answers = InMemoryAnswers()
    model = FakeModel(TextChunk("Mer"), TextChunk("haba"), DONE)

    events = await _read(_start(_producers(model, answers)))

    assert events == [TextChunk("Mer"), TextChunk("haba"), DONE]
    assert (answers.status, answers.result, answers.text) == ("completed", DONE, "Merhaba")


async def test_izleyici_giderse_cevap_tamamlanip_kaydedilir() -> None:
    answers, gate = InMemoryAnswers(), asyncio.Event()
    stream = _start(_producers(FakeModel(TextChunk("Mer"), gate, TextChunk("haba"), DONE), answers))

    events = stream.events()
    assert await anext(events) == TextChunk("Mer")
    assert answers.status == "streaming"
    await events.aclose()
    gate.set()

    async with asyncio.timeout(5):
        await answers.saved.wait()
    assert (answers.result, answers.text) == (DONE, "Merhaba")


async def test_yavas_izleyici_birakilir_ama_cevap_kaydedilir() -> None:
    answers = InMemoryAnswers()
    chunks = [TextChunk(str(number)) for number in range(5)]
    limits = replace(FAST, max_waiting_events=2)

    stream = _start(_producers(FakeModel(*chunks, DONE), answers, limits))
    async with asyncio.timeout(5):
        await answers.saved.wait()

    # İzleyici bekleyen iki parçayı alır, akış sonuç gelmeden kapanır.
    assert await _read(stream) == chunks[:2]
    assert answers.text == "01234"


async def test_modelin_hatasi_kaydedilir() -> None:
    answers = InMemoryAnswers()
    failed = AnswerFailed.without_usage(MODEL, "connection_lost")

    events = await _read(_start(_producers(FakeModel(TextChunk("Mer"), failed), answers)))

    assert events == [TextChunk("Mer"), failed]
    assert (answers.status, answers.result) == ("failed", failed)


async def test_beklenmeyen_hatada_mesaj_acik_kalmaz(caplog: pytest.LogCaptureFixture) -> None:
    answers = InMemoryAnswers()

    events = await _read(_start(_producers(FakeModel(RuntimeError("kod hatası")), answers)))

    assert events == [INTERRUPTED]
    assert answers.result == INTERRUPTED
    assert "answer.unexpected_error" in caplog.messages


async def test_sonuc_yazilirken_cikan_beklenmeyen_hatada_mesaj_kapatilir() -> None:
    answers = InMemoryAnswers(failures=1, error=RuntimeError("kod hatası"))

    assert await _read(_start(_producers(FakeModel(DONE), answers))) == [INTERRUPTED]
    assert answers.result == INTERRUPTED


async def test_susmayan_model_sure_sinirinda_kesilir() -> None:
    answers = InMemoryAnswers()
    limits = replace(FAST, answer_timeout=0.05)

    events = await _read(_start(_producers(FakeModel(asyncio.Event()), answers, limits)))

    assert events == [TIMED_OUT]
    assert answers.result == TIMED_OUT


async def test_veritabani_geri_gelince_sonuc_kaydedilir() -> None:
    answers = InMemoryAnswers(failures=3)

    assert await _read(_start(_producers(FakeModel(DONE), answers))) == [DONE]
    assert answers.result == DONE


async def test_veritabani_gelmezse_akis_sonucsuz_kapanir(
    caplog: pytest.LogCaptureFixture,
) -> None:
    answers = InMemoryAnswers(failures=1_000_000)
    limits = replace(FAST, save_timeout=0.05, save_retry_delay=0.01)

    assert await _read(_start(_producers(FakeModel(DONE), answers, limits))) == []
    assert "answer.not_saved" in caplog.messages


async def test_cevabi_bekci_kapattiysa_akis_sonucsuz_kapanir() -> None:
    answers = InMemoryAnswers(result=INTERRUPTED)

    assert await _read(_start(_producers(FakeModel(DONE), answers))) == []


async def test_sinir_doluysa_yer_verilmez_cevap_bitince_yer_acilir() -> None:
    producers = _producers(FakeModel(DONE), InMemoryAnswers(), replace(FAST, max_answers=1))
    slot = producers.acquire()
    with pytest.raises(TooManyAnswersError):
        producers.acquire()

    # Hiç başlamayan istek yerini geri verir, iki kez vermesi fazladan yer açmaz.
    slot.release()
    slot.release()
    await _read(_start(producers))
    await producers.shutdown()

    producers.acquire()
    with pytest.raises(TooManyAnswersError):
        producers.acquire()


async def test_kapanis_biten_cevabi_bekler() -> None:
    answers, gate = InMemoryAnswers(), asyncio.Event()
    producers = _producers(FakeModel(gate, DONE), answers, replace(FAST, shutdown_grace=5))
    _start(producers)
    asyncio.get_running_loop().call_later(0.05, gate.set)

    await producers.shutdown()

    assert answers.result == DONE


async def test_kapanista_yetismeyen_cevap_interrupted_olur() -> None:
    answers = InMemoryAnswers()
    producers = _producers(FakeModel(TextChunk("Mer"), asyncio.Event()), answers)
    stream = _start(producers)

    await producers.shutdown()

    assert answers.result == INTERRUPTED
    assert await _read(stream) == [TextChunk("Mer"), INTERRUPTED]


async def test_kapanis_gelmeyen_veritabanini_sonsuza_kadar_beklemez() -> None:
    answers = InMemoryAnswers(failures=1_000_000)
    limits = replace(FAST, save_retry_delay=0.01, shutdown_save=0.05)
    producers = _producers(FakeModel(asyncio.Event()), answers, limits)
    _start(producers)

    async with asyncio.timeout(5):
        await producers.shutdown()

    assert answers.result is None


async def test_streaming_yazilamasa_da_cevap_tamamlanir() -> None:
    answers = InMemoryAnswers(streaming_error=StorageUnavailableError("yok"))

    events = await _read(_start(_producers(FakeModel(TextChunk("Mer"), DONE), answers)))

    assert events == [TextChunk("Mer"), DONE]
    assert answers.result == DONE


async def test_cevap_vermeyen_veritabaninda_yazma_yeniden_denenir() -> None:
    # İlk iki yazma (streaming ve sonucun ilk denemesi) hiç dönmez.
    answers = InMemoryAnswers(hanging=2)
    limits = replace(FAST, write_timeout=0.05)

    events = await _read(_start(_producers(FakeModel(TextChunk("Mer"), DONE), answers, limits)))

    assert events == [TextChunk("Mer"), DONE]
    assert answers.result == DONE


@pytest.mark.parametrize("close", [asyncio.Event(), RuntimeError("kapanamadı")])
async def test_sonuc_geldiyse_kapanmayan_baglanti_onu_silmez(
    close: asyncio.Event | Exception,
) -> None:
    answers = InMemoryAnswers()
    limits = replace(FAST, answer_timeout=0.05)

    events = await _read(_start(_producers(FakeModel(DONE, close=close), answers, limits)))

    assert events == [DONE]
    assert answers.result == DONE


async def test_suresi_dolmus_cevap_kapanisi_bozmaz() -> None:
    """Süresi dolan ama bağlantısı kapanmayan bir cevap, diğerlerinin kaydını engellemez."""
    closed = asyncio.Event()
    stuck = FakeModel(asyncio.Event(), close=closed)
    answers = InMemoryAnswers()
    limits = replace(FAST, answer_timeout=0.01, shutdown_grace=0.05)
    producers = _producers(stuck, answers, limits)
    _start(producers)
    await stuck.closing.wait()
    asyncio.get_running_loop().call_later(0.2, closed.set)

    await producers.shutdown()

    assert answers.result is not None


async def test_kapanis_iptal_edilemeyen_yazmayi_beklemez() -> None:
    """psycopg, cevap vermeyen bir sorguyu iptal ederken 10 saniye daha bekleyebilir."""
    released = asyncio.Event()

    class Uncancellable(InMemoryAnswers):
        async def fail(self, answer_id: uuid.UUID, result: AnswerFailed) -> bool:
            while not released.is_set():
                with contextlib.suppress(asyncio.CancelledError):
                    await released.wait()
            return False

    limits = replace(FAST, shutdown_save=0.05, shutdown_cancel=0.05)
    producers = _producers(FakeModel(asyncio.Event()), Uncancellable(), limits)
    stream = _start(producers)

    async with asyncio.timeout(2):
        await producers.shutdown()

    released.set()
    assert await _read(stream) == []
