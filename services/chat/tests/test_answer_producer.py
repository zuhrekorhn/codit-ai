"""Cevabın istekten bağımsız üretilmesi. model ve veritabanı bellek içi sahtelerle taklit edilir."""

import asyncio
import contextlib
import uuid
from collections.abc import AsyncGenerator, Collection, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

import pytest

from chat_service.application.answer_producer import (
    AnswerProducers,
    ProducerLimits,
    TooManyAnswersError,
)
from chat_service.application.answer_stream import AnswerEvent, AnswerStream
from chat_service.application.load_images import LoadImages
from chat_service.domain.completion import (
    AnswerDone,
    AnswerFailed,
    AnswerSpending,
    CompletionRequest,
    Estimate,
    FailureCode,
    LoadedImage,
    SearchProgress,
    TextChunk,
)
from chat_service.domain.content import TextPart
from chat_service.domain.conversation import ModelPreference, Selection
from chat_service.domain.history import AttachedImage, HistoryMessage
from chat_service.domain.route import NO_GUESS, TaskGuess
from chat_service.ports.answers import StorageUnavailableError
from chat_service.ports.model_service import SpendingUnavailableError

pytestmark = pytest.mark.anyio
ANSWER, MODEL, BACKUP = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
REQUEST = CompletionRequest(
    ANSWER,
    (HistoryMessage("user", (TextPart("Merhaba"),)),),
    Selection("auto", None, MODEL, None, None, "none"),
    4096,
    datetime(2026, 12, 14, 9, 5, tzinfo=UTC),
    uuid.uuid4(),
)
DONE = AnswerDone(MODEL, None, "stop", 12, 7, 0, 0, 300, 1500, None, None, 2, False, 840, "v1")
INTERRUPTED = AnswerFailed.without_usage(MODEL, "interrupted")
TIMED_OUT = AnswerFailed.without_usage(MODEL, "timeout")
FAST = ProducerLimits(
    save_retry_delay=0,
    shutdown_grace=0.05,
    shutdown_save=1,
    cancel_poll=0.01,
    spending_timeout=0.2,
    spending_poll=0.01,
    shutdown_spending=0.1,
)
SPENT = AnswerSpending(
    False, BACKUP, MODEL, 12, 7, 300, 1500, 2, 5, ("counted_text",), True, 840, "v1", "low"
)
RUNNING = replace(SPENT, running=True, cost=0, cost_notes=("cost_unknown",))


class FakeModel:
    """Verilen olayları sırayla gönderir. Event görürse işaretlenmesini bekler, hatayı fırlatır."""

    def __init__(
        self,
        *script: AnswerEvent | asyncio.Event | Exception,
        close: asyncio.Event | Exception | None = None,
        spendings: Sequence[AnswerSpending | Exception | None] = (None,),
    ) -> None:
        # Harcama sorularının cevapları. Sonuncusu sonraki sorularda da tekrarlanır.
        self._spendings = list(spendings)
        self.spending_asked = 0
        self._script = script
        # Bağlantının kapanması: bekler ya da hata verir.
        self._close = close
        self.closing = asyncio.Event()
        # Durdurma ucuna gelen istekler. Gerçek model bundan sonra akışı kendisi bitirir.
        self.cancelled: list[uuid.UUID] = []
        self.cancel_received = asyncio.Event()
        self.requests: list[CompletionRequest] = []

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
        raise NotImplementedError

    async def cancel(self, answer_id: uuid.UUID) -> None:
        self.cancelled.append(answer_id)
        self.cancel_received.set()

    async def spending(self, answer_id: uuid.UUID) -> AnswerSpending | None:
        self.spending_asked += 1
        answer = self._spendings.pop(0) if len(self._spendings) > 1 else self._spendings[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def complete(self, request: CompletionRequest) -> AsyncGenerator[AnswerEvent]:
        self.requests.append(request)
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
    cancel_requested: bool = False
    # Bu kadar durdurma sorgusu hata verir.
    cancel_errors: list[Exception] = field(default_factory=list)
    cancel_polls: int = 0

    async def find_cancelled(self, answer_ids: Collection[uuid.UUID]) -> Collection[uuid.UUID]:
        self.cancel_polls += 1
        if self.cancel_errors:
            raise self.cancel_errors.pop()
        return list(answer_ids) if self.cancel_requested else []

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


class FakeFiles:
    def __init__(self, image: LoadedImage | None = None, *, hangs: bool = False) -> None:
        self._image = image
        self._hangs = hangs

    async def read(self, workspace_id: uuid.UUID, file_id: uuid.UUID) -> LoadedImage | None:
        if self._hangs:
            await asyncio.Event().wait()
        return self._image


def _producers(
    model: FakeModel,
    answers: InMemoryAnswers,
    limits: ProducerLimits = FAST,
    files: FakeFiles | None = None,
) -> AnswerProducers:
    return AnswerProducers(model, answers, LoadImages(files or FakeFiles()), limits)


def _start(producers: AnswerProducers, request: CompletionRequest = REQUEST) -> AnswerStream:
    return producers.start(producers.acquire(), request)


async def _read(stream: AnswerStream) -> list[AnswerEvent]:
    async with asyncio.timeout(5):
        return [event async for event in stream.events()]


async def test_cevap_akar_ve_kaydedilir() -> None:
    answers = InMemoryAnswers()
    model = FakeModel(TextChunk("Mer"), TextChunk("haba"), DONE)

    events = await _read(_start(_producers(model, answers)))

    assert events == [TextChunk("Mer"), TextChunk("haba"), DONE]
    assert (answers.status, answers.result, answers.text) == ("completed", DONE, "Merhaba")


async def test_aramayla_baslayan_cevap_akiyor_sayilir_ve_aramasi_izleyiciye_gider() -> None:
    answers, gate = InMemoryAnswers(), asyncio.Event()
    searching, searched = SearchProgress("started"), SearchProgress("done")
    model = FakeModel(searching, gate, searched, TextChunk("38 TL"), DONE)

    events = _start(_producers(model, answers)).events()
    first = await anext(events)
    # Metin gelmeden önce de sayfayı yenileyen kullanıcı cevabın aktığını görür.
    status = answers.status
    gate.set()
    rest = [event async for event in events]

    assert (first, status) == (searching, "streaming")
    assert rest == [searched, TextChunk("38 TL"), DONE]
    assert answers.text == "38 TL"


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


async def test_baska_kopyada_istenen_durdurma_modele_bir_kez_iletilir() -> None:
    """Durdurma isteği servisin başka bir kopyasına düştü, bu kopya onu yalnızca tabloda görür."""
    stopped = replace(DONE, finish_reason="cancelled")
    gate, answers = asyncio.Event(), InMemoryAnswers()
    model = FakeModel(TextChunk("Mer"), gate, stopped)
    stream = _start(_producers(model, answers))

    answers.cancel_requested = True
    async with asyncio.timeout(5):
        await model.cancel_received.wait()
        polls = answers.cancel_polls
        await asyncio.sleep(0.1)
    # Bağlantıyı üretici kesmez, model'in akışı bitirmesini bekler.
    assert answers.status == "streaming"
    gate.set()

    assert await _read(stream) == [TextChunk("Mer"), stopped]
    assert (answers.result, answers.text) == (stopped, "Mer")
    assert model.cancelled == [ANSWER]
    # Durdurulması iletilen cevap için tabloya artık bakılmaz.
    assert answers.cancel_polls == polls


async def test_durdurulmasi_istenmeyen_cevap_modele_iletilmez() -> None:
    gate, answers = asyncio.Event(), InMemoryAnswers()
    model = FakeModel(gate, DONE)
    stream = _start(_producers(model, answers))

    await asyncio.sleep(0.1)
    assert answers.cancel_polls > 0
    gate.set()

    assert await _read(stream) == [DONE]
    assert model.cancelled == []


async def test_akan_cevap_yokken_tabloya_bakilmaz() -> None:
    answers = InMemoryAnswers()
    producers = _producers(FakeModel(DONE), answers)
    await _read(_start(producers))
    await asyncio.sleep(0.05)
    polls = answers.cancel_polls

    await asyncio.sleep(0.1)

    assert answers.cancel_polls == polls


@pytest.mark.parametrize("error", [StorageUnavailableError("yok"), RuntimeError("kod hatası")])
async def test_durdurma_sorgusunun_hatasi_bakmayi_bitirmez(error: Exception) -> None:
    answers = InMemoryAnswers(cancel_requested=True, cancel_errors=[error])
    model = FakeModel(asyncio.Event())
    producers = _producers(model, answers)
    _start(producers)

    async with asyncio.timeout(5):
        await model.cancel_received.wait()

    await producers.shutdown()


def _spent(code: FailureCode, spending: AnswerSpending = SPENT) -> AnswerFailed:
    """Harcaması model'den öğrenilen hata. Beklenen alanlar elle yazıldı."""
    return AnswerFailed(
        code,
        BACKUP,
        MODEL,
        12,
        7,
        300,
        1500,
        spending.cost,
        True,
        "v1",
        reasoning_effort="low",
        platform_cost=5,
        cost_notes=spending.cost_notes,
        latency_ms=840,
    )


LOST = AnswerFailed.without_usage(MODEL, "connection_lost")


@pytest.mark.parametrize(
    ("step", "code"),
    [(LOST, "connection_lost"), (RuntimeError("kod hatası"), "interrupted")],
    ids=["baglanti-koptu", "beklenmeyen-hata"],
)
async def test_bilinmeyen_harcama_modele_sorulur(
    step: AnswerFailed | Exception, code: FailureCode
) -> None:
    answers, model = InMemoryAnswers(), FakeModel(step, spendings=[SPENT])

    events = await _read(_start(_producers(model, answers)))

    assert events == [_spent(code)]
    assert answers.result == _spent(code)
    # Biten harcama için durdurma istenmez.
    assert (model.spending_asked, model.cancelled) == (1, [])


async def test_suresi_dolan_cevabin_harcamasi_baglanti_kapaninca_sorulur() -> None:
    model = FakeModel(asyncio.Event(), spendings=[SPENT])

    events = await _read(
        _start(_producers(model, InMemoryAnswers(), replace(FAST, answer_timeout=0.05)))
    )

    assert model.closing.is_set()
    assert events == [_spent("timeout")]


async def test_suren_cevap_durdurulur_ve_sonucu_beklenir() -> None:
    script: list[AnswerSpending | Exception | None] = [
        SpendingUnavailableError("503"),
        RUNNING,
        RUNNING,
        SPENT,
    ]
    model = FakeModel(LOST, spendings=script)

    assert await _read(_start(_producers(model, InMemoryAnswers()))) == [_spent("connection_lost")]
    assert (model.spending_asked, model.cancelled) == (4, [ANSWER])


async def test_bitmeyen_harcamanin_son_tahmini_yazilir() -> None:
    model = FakeModel(LOST, spendings=[RUNNING])

    assert await _read(_start(_producers(model, InMemoryAnswers()))) == [
        _spent("connection_lost", RUNNING)
    ]


@pytest.mark.parametrize(
    "answer",
    [None, SpendingUnavailableError("503"), RuntimeError("kod hatası")],
    ids=["kayit-yok", "ulasilamiyor", "beklenmeyen-hata"],
)
async def test_harcama_ogrenilemezse_bilinmiyor_yazilir(answer: Exception | None) -> None:
    answers = InMemoryAnswers()

    await _read(_start(_producers(FakeModel(LOST, spendings=[answer]), answers)))

    assert answers.result == LOST
    assert LOST.cost_notes == ("cost_unknown",)


@pytest.mark.parametrize(
    "result",
    [DONE, AnswerFailed.not_charged(MODEL, "model_unavailable"), _spent("provider_error")],
    ids=["tamamlandi", "model-reddetti", "modelin-kendi-hatasi"],
)
async def test_bilinen_harcama_sorulmaz(result: AnswerEvent) -> None:
    model = FakeModel(result, spendings=[SPENT])

    assert await _read(_start(_producers(model, InMemoryAnswers()))) == [result]
    assert model.spending_asked == 0


async def test_kapanista_kesilen_cevabin_harcamasi_sorulur_ama_kapanis_uzamaz() -> None:
    answers = InMemoryAnswers()
    model = FakeModel(TextChunk("Mer"), asyncio.Event(), spendings=[RUNNING])
    producers = _producers(model, answers, replace(FAST, spending_timeout=30))
    _start(producers)

    async with asyncio.timeout(2):
        await producers.shutdown()

    assert answers.result == _spent("interrupted", RUNNING)


async def test_kapanis_suren_soruyu_kisaltir() -> None:
    answers = InMemoryAnswers()
    model = FakeModel(LOST, spendings=[RUNNING])
    producers = _producers(model, answers, replace(FAST, spending_timeout=30))
    _start(producers)

    async with asyncio.timeout(2):
        await producers.shutdown()

    assert answers.result == _spent("connection_lost", RUNNING)


PHOTO = AttachedImage(uuid.uuid4(), 640, 480)
WITH_PHOTO = replace(
    REQUEST, messages=(HistoryMessage("user", (), (PHOTO,)),), workspace_id=uuid.uuid4()
)


async def test_gorsel_cevaptan_once_okunup_modele_verilir() -> None:
    image = LoadedImage("image/png", b"PNG")
    model = FakeModel(DONE)

    await _read(_start(_producers(model, InMemoryAnswers(), files=FakeFiles(image)), WITH_PHOTO))

    (request,) = model.requests
    assert request.images == {PHOTO.file_id: image}


async def test_gorsel_okunurken_kesilen_cevabin_harcamasi_kesin_sifirdir() -> None:
    limits = replace(FAST, answer_timeout=0.05)
    model, answers = FakeModel(DONE), InMemoryAnswers()

    await _read(_start(_producers(model, answers, limits, FakeFiles(hangs=True)), WITH_PHOTO))

    assert answers.result == AnswerFailed.not_charged(MODEL, "timeout")
    assert (model.requests, model.spending_asked) == ([], 0)


async def test_gorselli_cevaplarin_yeri_ayrica_sinirlidir() -> None:
    limits = replace(FAST, max_image_answers=1)
    producers = _producers(FakeModel(DONE), InMemoryAnswers(), limits)
    slot = producers.acquire(has_images=True)

    with pytest.raises(TooManyAnswersError):
        producers.acquire(has_images=True)
    producers.acquire()

    slot.release()
    producers.acquire(has_images=True)
