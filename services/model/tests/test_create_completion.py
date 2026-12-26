"""Cevap üretme senaryosu, bellek içi sahte bir katalog ve sahte modeller ile.

Tutarlar elle hesaplandı, birimi USD mikro-cent. Ana model 1 milyon token için 3 $ ve 15 $,
yedek model 1 $ ve 2 $.
"""

import asyncio
import dataclasses
import logging
import time
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Sequence
from contextlib import aclosing, asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fake_provider_keys import no_keys

from model_service.application.create_completion import (
    CompletionEvent,
    CompletionExistsError,
    CompletionRequest,
    CreateCompletion,
    SystemPromptMissingError,
    UnknownModelError,
    random_retry_delay,
)
from model_service.domain.completion import (
    CompletionDone,
    CompletionFailed,
    Finished,
    FinishReason,
    ProviderError,
    ProviderErrorKind,
    StreamPart,
    TextChunk,
)
from model_service.domain.history import ContextTooLongError
from model_service.domain.message import (
    UNSEEN_NOTE,
    ChatMessage,
    InputImage,
    estimate_history_tokens,
)
from model_service.domain.pricing import LongInputPrice, TokenPrice
from model_service.domain.selection import (
    AnswerLimits,
    CatalogModel,
    ReasoningEffort,
    RoutingRule,
    RoutingUnavailableError,
    estimate,
)
from model_service.domain.spending import CompletionSpending
from model_service.domain.system_prompt import SystemPrompt
from model_service.domain.usage import SearchSpending, TokenUsage
from model_service.domain.web_search import SearchStep, WebSource
from model_service.ports.cancellations import CancellationsUnavailableError
from model_service.ports.spendings import SpendingsUnavailableError
from model_service.ports.thinking_counts import ThinkingCountsUnavailableError

pytestmark = pytest.mark.anyio
NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
PRICE = TokenPrice(300_000_000, 1_500_000_000, None, None, NOW)
CHEAP = TokenPrice(100_000_000, 200_000_000, None, None, NOW)


def _model(name: str, price: TokenPrice, max_output: int) -> CatalogModel:
    return CatalogModel(
        uuid.uuid4(), "fake", "text", "active", name, 100_000, max_output, None, (price,)
    )


PRIMARY = _model("ana", PRICE, 1_000)
FALLBACK = _model("yedek", CHEAP, 400)
# Metni boş, yarıda kesilen cevabın sayılarına karışmaz.
PROMPT = SystemPrompt("v-test", "")
DONE = Finished("stop", TokenUsage(9, 22))
# Aynı model geçici hatadan sonra bir kez daha denenir, sustuktan sonra denenmez.
BUSY = ProviderError("429", "transient", may_be_billed=False)
SILENT = ProviderError("ReadTimeout", "interrupted")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class InMemoryCatalog:
    def __init__(self, *models: CatalogModel) -> None:
        self._models = {model.id: model for model in models}

    async def model(self, model_id: uuid.UUID) -> CatalogModel | None:
        return self._models.get(model_id)

    async def rule(self, task_type: str) -> RoutingRule | None:
        raise NotImplementedError


class FixedPrompt:
    """Yayındaki sürüm. reads, sürümün kaç kez okunduğunu sayar."""

    def __init__(self, *prompts: SystemPrompt | None) -> None:
        self._prompts = list(prompts)
        self.reads = 0

    async def live(self) -> SystemPrompt | None:
        self.reads += 1
        # Her okumada sıradaki sürüm gelir: araya yayına alınan bir sürüm gibi.
        return self._prompts[min(self.reads, len(self._prompts)) - 1]


class InMemoryClaims:
    def __init__(self) -> None:
        self.claimed: set[uuid.UUID] = set()

    async def claim(self, message_id: uuid.UUID) -> bool:
        if message_id in self.claimed:
            return False
        self.claimed.add(message_id)
        return True


class InMemoryCancellations:
    """after verilirse işaret ilk bakıştan o kadar saniye sonra konmuş olur."""

    def __init__(self, after: float | None = None, *, available: bool = True) -> None:
        self._after = after
        self._available = available
        self._first_look: float | None = None

    async def request(self, message_id: uuid.UUID) -> None:
        raise NotImplementedError

    async def requested(self, message_id: uuid.UUID) -> bool:
        if not self._available:
            raise CancellationsUnavailableError("ConnectionError")
        now = asyncio.get_running_loop().time()
        self._first_look = now if self._first_look is None else self._first_look
        return self._after is not None and now - self._first_look >= self._after


class InMemorySpendings:
    """Yazılan harcamaları sırasıyla tutar."""

    def __init__(self, *, available: bool = True) -> None:
        self._available = available
        self.saved: list[CompletionSpending] = []

    async def save(self, message_id: uuid.UUID, spending: CompletionSpending) -> None:
        if not self._available:
            raise SpendingsUnavailableError("ConnectionError")
        self.saved.append(spending)

    async def load(self, message_id: uuid.UUID) -> CompletionSpending | None:
        raise NotImplementedError


class InMemoryThinkingCounts:
    """Yazılan düşünme sayılarını tutar. seconds kadar bekletir, error verilirse yazmaz."""

    def __init__(self, seconds: float = 0, error: Exception | None = None) -> None:
        self._seconds = seconds
        self._error = error
        self.saved: list[tuple[uuid.UUID, ReasoningEffort, int]] = []

    async def add(self, model_id: uuid.UUID, effort: ReasoningEffort, tokens: int) -> None:
        await asyncio.sleep(self._seconds)
        if self._error is not None:
            raise self._error
        self.saved.append((model_id, effort, tokens))


Script = list[StreamPart | ProviderError | float]


class FakeGateway:
    """Model adına göre parçaları akıtır. Sayı o kadar saniye susar, istisna orada fırlatılır."""

    def __init__(self, **scripts: Script) -> None:
        self._scripts = scripts
        self._second: dict[str, Script] = {}
        self.calls: list[tuple[str, int]] = []
        self.efforts: list[tuple[str, ReasoningEffort | None]] = []
        self.messages: list[Sequence[ChatMessage]] = []
        self.system_prompts: list[str] = []
        self.closed: list[str] = []
        self.max_searches: list[int] = []
        self.cached: list[tuple[str, bool]] = []
        self.silences: list[tuple[str, float | None]] = []

    def then(self, **scripts: Script) -> "FakeGateway":
        """Modelin ikinci çağrıda vereceği cevap. Verilmezse ilkinin aynısıdır."""
        self._second = scripts
        return self

    async def stream(
        self,
        model: str,
        system_prompt: str,
        messages: Sequence[ChatMessage],
        max_output_tokens: int,
        reasoning_effort: ReasoningEffort | None,
        max_searches: int = 0,
        cache_prompt: bool = False,
        first_silence: float | None = None,
    ) -> AsyncGenerator[StreamPart]:
        self.silences.append((model, first_silence))
        self.cached.append((model, cache_prompt))
        again = model in [name for name, _ in self.calls]
        script = self._second.get(model, self._scripts[model]) if again else self._scripts[model]
        self.system_prompts.append(system_prompt)
        self.max_searches.append(max_searches)
        self.calls.append((model, max_output_tokens))
        self.efforts.append((model, reasoning_effort))
        self.messages.append(messages)
        try:
            for step in script:
                if isinstance(step, ProviderError):
                    raise step
                if isinstance(step, float):
                    await asyncio.sleep(step)
                else:
                    yield step
        finally:
            self.closed.append(model)


def _request(
    primary: CatalogModel = PRIMARY, fallback: CatalogModel | None = FALLBACK, seconds: float = 60
) -> CompletionRequest:
    return CompletionRequest(
        message_id=uuid.uuid4(),
        # 40 bayt, yarıda kesilirse 10 token sayılır.
        messages=[ChatMessage("user", "a" * 40)],
        primary_model_id=primary.id,
        fallback_model_id=None if fallback is None else fallback.id,
        max_output_tokens=1_000,
        deadline_at=NOW + timedelta(seconds=seconds),
    )


async def _run(
    gateway: FakeGateway,
    request: CompletionRequest | None = None,
    models: Sequence[CatalogModel] = (PRIMARY, FALLBACK),
    claims: InMemoryClaims | None = None,
    cancellations: InMemoryCancellations | None = None,
    system_prompt: SystemPrompt = PROMPT,
    retry_delay: float = 0,
    spendings: InMemorySpendings | None = None,
    thinking: InMemoryThinkingCounts | None = None,
) -> list[CompletionEvent]:
    create = CreateCompletion(
        InMemoryCatalog(*models),
        claims or InMemoryClaims(),
        cancellations or InMemoryCancellations(),
        spendings or InMemorySpendings(),
        thinking or InMemoryThinkingCounts(),
        gateway,
        FixedPrompt(system_prompt),
        no_keys(),
        clock=lambda: NOW,
        cancel_poll_seconds=0.01,
        retry_delay=lambda: retry_delay,
    )
    completion = await create(request or _request())
    async with aclosing(completion.events()) as events:
        return [event async for event in events]


def _without_latency(event: CompletionEvent) -> CompletionEvent:
    assert isinstance(event, CompletionDone | CompletionFailed)
    assert event.latency_ms >= 0
    return dataclasses.replace(event, latency_ms=0)


def _extra(event: CompletionEvent) -> tuple[int, int, tuple[str, ...]]:
    """Cevabın tutarı, platformun ödediği ek tutar ve notlar."""
    assert isinstance(event, CompletionDone | CompletionFailed)
    return event.cost, event.platform_cost, event.cost_notes


def _without_extra(event: CompletionEvent) -> CompletionEvent:
    """Ek tutarı denemeyen testler için. Onun testleri dosyanın sonunda."""
    event = _without_latency(event)
    assert isinstance(event, CompletionDone | CompletionFailed)
    return dataclasses.replace(event, platform_cost=0, cost_notes=(), fallback_from_cost=0)


async def test_cevap_akar_ve_gercek_maliyetle_biter() -> None:
    gateway = FakeGateway(ana=[TextChunk("Mer"), TextChunk("haba"), DONE])

    *chunks, last = await _run(gateway)

    assert chunks == [TextChunk("Mer"), TextChunk("haba")]
    # 9 x 300 + 22 x 1.500 = 2.700 + 33.000.
    assert _without_latency(last) == CompletionDone(
        PRIMARY.id, None, "stop", TokenUsage(9, 22), PRICE, 35_700, False, 0, "v-test"
    )
    assert gateway.calls == [("ana", 1_000)]


async def test_ana_model_baslamadan_hata_verirse_yedek_kendi_siniriyla_cagrilir() -> None:
    gateway = FakeGateway(ana=[SILENT], yedek=[TextChunk("Selam"), DONE])

    *chunks, last = await _run(gateway)

    assert chunks == [TextChunk("Selam")]
    # 9 x 100 + 22 x 200 = 900 + 4.400.
    assert _without_extra(last) == CompletionDone(
        FALLBACK.id, PRIMARY.id, "stop", TokenUsage(9, 22), CHEAP, 5_300, False, 0, "v-test"
    )
    assert gateway.calls == [("ana", 1_000), ("yedek", 400)]


async def test_metin_basladiktan_sonraki_hata_yedege_gecmez() -> None:
    # 10 giriş x 300 = 3.000 ve "Merhaba!" 8 bayt, yani 2 çıkış x 1.500 = 3.000.
    gateway = FakeGateway(ana=[TextChunk("Merhaba!"), ProviderError("stream_error", "interrupted")])

    *chunks, last = await _run(gateway)

    assert chunks == [TextChunk("Merhaba!")]
    assert _without_extra(last) == CompletionFailed(
        PRIMARY.id, None, "provider_error", TokenUsage(10, 2), PRICE, 6_000, True, 0, "v-test"
    )
    assert gateway.calls == [("ana", 1_000)]


async def test_iki_model_de_hata_verirse_son_denenen_bildirilir() -> None:
    gateway = FakeGateway(ana=[SILENT], yedek=[SILENT])

    (last,) = await _run(gateway)

    assert _without_extra(last) == CompletionFailed(
        FALLBACK.id, PRIMARY.id, "provider_error", None, None, 0, False, 0, "v-test"
    )


async def test_yedegi_olmayan_secimde_hata_cevabi_bitirir() -> None:
    (last,) = await _run(FakeGateway(ana=[SILENT]), _request(fallback=None))

    assert _without_extra(last) == CompletionFailed(
        PRIMARY.id, None, "provider_error", None, None, 0, False, 0, "v-test"
    )


async def test_sure_akarken_dolarsa_cevap_timeout_ile_biter() -> None:
    gateway = FakeGateway(ana=[TextChunk("Merhaba!"), 5.0, DONE])

    async with asyncio.timeout(2):
        *chunks, last = await _run(gateway, _request(seconds=0.05))

    assert chunks == [TextChunk("Merhaba!")]
    assert _without_extra(last) == CompletionFailed(
        PRIMARY.id, None, "timeout", TokenUsage(10, 2), PRICE, 6_000, True, 0, "v-test"
    )
    assert gateway.closed == ["ana"]


async def test_sure_metinden_once_dolarsa_yedege_gecilmez() -> None:
    gateway = FakeGateway(ana=[5.0, DONE], yedek=[DONE])

    async with asyncio.timeout(2):
        (last,) = await _run(gateway, _request(seconds=0.05))

    assert _without_extra(last) == CompletionFailed(
        PRIMARY.id, None, "timeout", None, None, 0, False, 0, "v-test"
    )
    assert gateway.calls == [("ana", 1_000)]


async def test_suresi_gecmis_istekte_model_hic_cagrilmaz() -> None:
    gateway = FakeGateway(ana=[DONE])

    (last,) = await _run(gateway, _request(seconds=0))

    assert isinstance(last, CompletionFailed)
    assert last.code == "timeout"
    assert gateway.calls == []


async def test_sayilar_gelmeden_tamamlanan_cevap_tahminle_hesaplanir() -> None:
    *_, last = await _run(FakeGateway(ana=[TextChunk("Merhaba!"), Finished("length", None)]))

    assert _without_extra(last) == CompletionDone(
        PRIMARY.id, None, "length", TokenUsage(10, 2), PRICE, 6_000, True, 0, "v-test"
    )


async def test_secimden_sonra_pasiflesen_model_yine_cevap_verir() -> None:
    inactive = dataclasses.replace(PRIMARY, status="inactive")

    *_, last = await _run(FakeGateway(ana=[DONE]), models=[inactive])

    assert isinstance(last, CompletionDone)


async def test_fiyat_istegin_geldigi_andaki_fiyattir() -> None:
    planned = TokenPrice(1, 1, None, None, NOW + timedelta(seconds=1))
    model = dataclasses.replace(PRIMARY, prices=(planned, PRICE))

    *_, last = await _run(FakeGateway(ana=[DONE]), models=[model])

    assert isinstance(last, CompletionDone)
    assert last.price == PRICE


@pytest.mark.parametrize(
    ("input_tokens", "applied", "cost"),
    [
        # 1.000 x 300 = 300.000 ve 10 x 1.500 = 15.000.
        (1_000, (300_000_000, 1_500_000_000), 315_000),
        # 1.001 x 600 = 600.600 ve 10 x 2.250 = 22.500.
        (1_001, (600_000_000, 2_250_000_000), 623_100),
    ],
)
async def test_uzun_giriste_maliyet_ve_bildirilen_fiyat_zamlidir(
    input_tokens: int, applied: tuple[int, int], cost: int
) -> None:
    long = LongInputPrice(1_000, 600_000_000, 2_250_000_000, None, None)
    model = dataclasses.replace(PRIMARY, prices=(dataclasses.replace(PRICE, long_input=long),))
    finished = Finished("stop", TokenUsage(input_tokens, 10))

    *_, last = await _run(FakeGateway(ana=[finished]), models=[model])

    assert isinstance(last, CompletionDone)
    assert (last.price.input_per_mtok, last.price.output_per_mtok) == applied
    assert last.cost == cost


async def test_yarida_kopan_uzun_cevabin_hatasi_da_zamli_fiyati_tasir() -> None:
    # 40 baytlık soru 10 token, 8 baytlık cevap 2 token sayılır. 10 x 600 ve 2 x 2.250.
    long = LongInputPrice(9, 600_000_000, 2_250_000_000, None, None)
    model = dataclasses.replace(PRIMARY, prices=(dataclasses.replace(PRICE, long_input=long),))
    gateway = FakeGateway(ana=[TextChunk("b" * 8), ProviderError("500", "transient")])

    *_, last = await _run(gateway, models=[model])

    assert isinstance(last, CompletionFailed)
    assert last.price is not None
    assert (last.price.input_per_mtok, last.price.output_per_mtok) == (600_000_000, 2_250_000_000)
    assert last.cost == 10_500


async def test_istenen_sinir_modelin_sinirini_asamaz() -> None:
    gateway = FakeGateway(ana=[DONE])

    await _run(gateway, models=[dataclasses.replace(PRIMARY, max_output_tokens=50)])

    assert gateway.calls == [("ana", 50)]


@pytest.mark.parametrize(
    ("primary", "fallback"), [("low", "none"), ("medium", None), (None, "low")]
)
async def test_her_model_kendi_dusunme_ayariyla_cagrilir(
    primary: ReasoningEffort | None, fallback: ReasoningEffort | None
) -> None:
    gateway = FakeGateway(ana=[BUSY], yedek=[DONE])
    models = [
        dataclasses.replace(PRIMARY, reasoning_effort=primary),
        dataclasses.replace(FALLBACK, reasoning_effort=fallback),
    ]

    *_, last = await _run(gateway, models=models)

    # Geçici hatadan sonra ana model bir kez daha denenir.
    assert gateway.efforts == [("ana", primary), ("ana", primary), ("yedek", fallback)]
    # Sonuçta cevabı veren modelin ayarı yazar.
    assert isinstance(last, CompletionDone)
    assert last.reasoning_effort == fallback


async def test_hatada_son_denenen_modelin_dusunme_ayari_yazar() -> None:
    models = [
        dataclasses.replace(PRIMARY, reasoning_effort="low"),
        dataclasses.replace(FALLBACK, reasoning_effort="none"),
    ]

    *_, last = await _run(FakeGateway(ana=[SILENT], yedek=[SILENT]), models=models)

    assert isinstance(last, CompletionFailed)
    assert (last.model_id, last.reasoning_effort) == (FALLBACK.id, "none")


async def test_katalogda_olmayan_ana_model_akis_baslamadan_reddedilir() -> None:
    with pytest.raises(UnknownModelError):
        await _run(FakeGateway(), models=[FALLBACK])


async def test_fiyati_olmayan_ana_model_akis_baslamadan_reddedilir() -> None:
    with pytest.raises(RoutingUnavailableError):
        await _run(FakeGateway(), models=[dataclasses.replace(PRIMARY, prices=())])


async def test_kullanilamayan_yedek_denenmez() -> None:
    unpriced = dataclasses.replace(FALLBACK, prices=())
    gateway = FakeGateway(ana=[SILENT])

    (last,) = await _run(gateway, models=[PRIMARY, unpriced])

    assert isinstance(last, CompletionFailed)
    assert (last.model_id, last.fallback_from_model_id) == (PRIMARY.id, None)


async def test_izleyici_giderse_modele_giden_akis_hemen_kapanir() -> None:
    gateway = FakeGateway(ana=[TextChunk("Mer"), 5.0, DONE])
    create = CreateCompletion(
        InMemoryCatalog(PRIMARY),
        InMemoryClaims(),
        InMemoryCancellations(),
        InMemorySpendings(),
        InMemoryThinkingCounts(),
        gateway,
        FixedPrompt(PROMPT),
        no_keys(),
        clock=lambda: NOW,
    )
    completion = await create(_request())

    async with aclosing(completion.events()) as events:
        assert await anext(events) == TextChunk("Mer")

    assert gateway.closed == ["ana"]


async def test_yedegin_kurtardigi_hata_loga_yazilir(caplog: pytest.LogCaptureFixture) -> None:
    gateway = FakeGateway(ana=[SILENT], yedek=[DONE])

    await _run(gateway)

    (record,) = [r for r in caplog.records if r.message == "completion.attempt_failed"]
    assert (record.__dict__["model_id"], record.__dict__["reason"]) == (
        str(PRIMARY.id),
        "ReadTimeout",
    )


async def test_istek_ne_derse_desin_cevap_ust_sinirda_biter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Gerçek sınır 5 dakika, testte kısaltıldı.
    limit = timedelta(seconds=0.05)
    monkeypatch.setattr("model_service.application.create_completion.COMPLETION_DEADLINE", limit)

    async with asyncio.timeout(2):
        (last,) = await _run(FakeGateway(ana=[5.0, DONE]), _request(seconds=3_600))

    assert isinstance(last, CompletionFailed)
    assert last.code == "timeout"


async def test_sistem_promptu_iki_modele_de_gider_ve_surumu_sonucta_yazar() -> None:
    gateway = FakeGateway(ana=[SILENT], yedek=[DONE])

    (last,) = await _run(gateway, system_prompt=SystemPrompt("v-7", "Kısa yaz."))

    assert gateway.system_prompts == ["Kısa yaz.", "Kısa yaz."]
    assert isinstance(last, CompletionDone)
    assert last.system_prompt_version == "v-7"


async def test_surum_bir_kez_okunur_araya_giren_yayin_yedegi_degistirmez() -> None:
    gateway = FakeGateway(ana=[SILENT], yedek=[DONE])
    prompt = FixedPrompt(SystemPrompt("v-7", "Kısa yaz."), SystemPrompt("v-8", "Uzun yaz."))
    create = CreateCompletion(
        InMemoryCatalog(PRIMARY, FALLBACK),
        InMemoryClaims(),
        InMemoryCancellations(),
        InMemorySpendings(),
        InMemoryThinkingCounts(),
        gateway,
        prompt,
        no_keys(),
        clock=lambda: NOW,
        cancel_poll_seconds=0.01,
        retry_delay=lambda: 0,
    )

    completion = await create(_request())
    async with aclosing(completion.events()) as events:
        *_, last = [event async for event in events]

    assert prompt.reads == 1
    assert gateway.system_prompts == ["Kısa yaz.", "Kısa yaz."]
    assert isinstance(last, CompletionDone)
    assert last.system_prompt_version == "v-7"


async def test_yayinda_surum_yoksa_saglayici_cagrilmaz_mesaj_harcanmaz() -> None:
    gateway = FakeGateway(ana=[DONE])
    claims = InMemoryClaims()
    create = CreateCompletion(
        InMemoryCatalog(PRIMARY),
        claims,
        InMemoryCancellations(),
        InMemorySpendings(),
        InMemoryThinkingCounts(),
        gateway,
        FixedPrompt(None),
        no_keys(),
        clock=lambda: NOW,
    )

    with pytest.raises(SystemPromptMissingError):
        await create(_request())

    assert (gateway.system_prompts, claims.claimed) == ([], set())


async def test_yarida_kalan_cevapta_sistem_promptu_da_sayilir() -> None:
    gateway = FakeGateway(ana=[TextChunk("Merhaba!"), ProviderError("stream_error", "interrupted")])

    *_, last = await _run(gateway, system_prompt=SystemPrompt("v-7", "p" * 20))

    assert isinstance(last, CompletionFailed)
    # 20 + 40 bayt, yani 15 giriş x 300 = 4.500 ve 2 çıkış x 1.500 = 3.000.
    assert (last.usage, last.cost) == (TokenUsage(15, 2), 7_500)
    assert last.system_prompt_version == "v-7"


def _long_request() -> CompletionRequest:
    """Önünde eski bir çift olan istek.

    Son soru tek başına 530 token'dır (500 + 10 + 40 / 2). 1.000 token'lık cevapla birlikte
    1.530'luk pencereye tam sığar, eski çift sığmaz.
    """
    old = [ChatMessage("user", "a" * 2_000), ChatMessage("assistant", "b" * 2_000)]
    request = _request()
    return dataclasses.replace(request, messages=[*old, *request.messages])


async def test_uzun_gecmis_iki_modele_de_kirpilmis_gider() -> None:
    gateway = FakeGateway(ana=[SILENT], yedek=[DONE])
    request = _long_request()

    await _run(
        gateway, request, models=[dataclasses.replace(PRIMARY, context_window=1_530), FALLBACK]
    )

    assert gateway.messages == [request.messages[2:], request.messages[2:]]


async def test_yedege_sigmayan_gecmis_onun_icin_ozetiyle_yeniden_kirpilir() -> None:
    gateway = FakeGateway(ana=[SILENT], yedek=[DONE])
    request = dataclasses.replace(_long_request(), summary="Logo yeşil olacak.")
    small = dataclasses.replace(FALLBACK, context_window=2_000)

    await _run(gateway, request, models=[PRIMARY, small])

    whole, trimmed = gateway.messages
    assert len(whole) == 3
    (question,) = trimmed
    # Kırpma asıl geçmişten yapılır, özet bir kez eklenir.
    assert question.text.count("Logo yeşil olacak.") == 1
    assert question.text.endswith("a" * 40)


async def test_soru_yedege_hic_sigmiyorsa_yalnizca_ana_model_cagrilir() -> None:
    gateway = FakeGateway(ana=[SILENT])
    small = dataclasses.replace(FALLBACK, context_window=900)

    *_, last = await _run(gateway, _request(), models=[PRIMARY, small])

    assert isinstance(last, CompletionFailed)
    assert last.fallback_from_model_id is None
    assert [name for name, _ in gateway.calls] == ["ana"]


@pytest.mark.parametrize("wanted", [None, 300])
@pytest.mark.parametrize("window", [1_440, 2_000, 3_000, 100_000])
@pytest.mark.parametrize("summary", [None, "Logo yeşil olacak."])
async def test_modellere_giden_mesajlar_rezervi_asmaz(
    wanted: int | None, window: int, summary: str | None
) -> None:
    request = dataclasses.replace(_long_request(), summary=summary)
    fallback = dataclasses.replace(FALLBACK, context_window=window)
    result = estimate(
        RoutingRule(PRIMARY, fallback),
        "auto",
        None,
        request.messages,
        NOW,
        AnswerLimits(max_output_tokens=wanted),
        summary=summary,
    )
    gateway = FakeGateway(ana=[SILENT], yedek=[DONE])

    await _run(
        gateway,
        dataclasses.replace(request, max_output_tokens=result.max_output_tokens),
        models=[PRIMARY, fallback],
    )

    assert result.selection.fallback_model_id == fallback.id
    costs = [
        estimate_history_tokens(messages) * price.input_per_mtok // 1_000_000
        + output * price.output_per_mtok // 1_000_000
        for messages, (_, output), price in zip(
            gateway.messages, gateway.calls, (PRICE, CHEAP), strict=True
        )
    ]
    assert result.estimated_cost == max(costs)


async def test_kisa_istenen_cevapta_gecmis_yine_modelin_sinirina_gore_kirpilir() -> None:
    gateway = FakeGateway(ana=[DONE])
    request = dataclasses.replace(_long_request(), max_output_tokens=10)
    # Cevaba yalnızca 10 token ayrılsaydı eski çift de sığardı. Tahmin onu saymadı.
    model = dataclasses.replace(PRIMARY, context_window=2_600, max_output_tokens=1_000)

    await _run(gateway, request, models=[model, FALLBACK])

    assert gateway.messages == [request.messages[2:]]


async def test_sigan_gecmis_oldugu_gibi_gider() -> None:
    gateway = FakeGateway(ana=[DONE])
    request = _long_request()

    await _run(gateway, request)

    assert gateway.messages == [request.messages]


async def test_yarida_kalan_cevapta_yalnizca_giden_mesajlar_sayilir() -> None:
    gateway = FakeGateway(ana=[TextChunk("Merhaba!"), ProviderError("stream_error", "interrupted")])

    *_, last = await _run(
        gateway, _long_request(), models=[dataclasses.replace(PRIMARY, context_window=1_530)]
    )

    assert isinstance(last, CompletionFailed)
    assert last.usage == TokenUsage(10, 2)


async def test_sigmayan_soru_mesaji_harcamadan_reddedilir() -> None:
    claims = InMemoryClaims()

    with pytest.raises(ContextTooLongError):
        await _run(
            FakeGateway(),
            models=[dataclasses.replace(PRIMARY, context_window=1_529)],
            claims=claims,
        )

    assert claims.claimed == set()


async def test_gorsel_modeli_cevap_uretemez() -> None:
    image = dataclasses.replace(PRIMARY, kind="image", max_output_tokens=None, prices=())

    with pytest.raises(UnknownModelError):
        await _run(FakeGateway(), models=[image])


@pytest.mark.parametrize("first", [DONE, SILENT])
async def test_ayni_mesaj_ikinci_kez_cevap_uretmez(first: Finished | ProviderError) -> None:
    # İlk cevap hatayla bitse de kural aynıdır.
    gateway, claims, request = FakeGateway(ana=[first]), InMemoryClaims(), _request(fallback=None)
    await _run(gateway, request, claims=claims)

    with pytest.raises(CompletionExistsError):
        await _run(gateway, request, claims=claims)

    assert len(gateway.calls) == 1


async def test_reddedilen_istek_mesaji_harcamaz() -> None:
    claims = InMemoryClaims()

    with pytest.raises(UnknownModelError):
        await _run(FakeGateway(), models=[], claims=claims)

    assert claims.claimed == set()


async def test_durdurulan_cevap_o_ana_kadarki_maliyetle_biter() -> None:
    gateway = FakeGateway(ana=[TextChunk("Merhaba!"), 5.0, DONE], yedek=[DONE])

    async with asyncio.timeout(2):
        *chunks, last = await _run(gateway, cancellations=InMemoryCancellations(after=0.05))

    assert chunks == [TextChunk("Merhaba!")]
    # 10 giriş x 300 = 3.000 ve "Merhaba!" 8 bayt, yani 2 çıkış x 1.500 = 3.000.
    assert _without_extra(last) == CompletionDone(
        PRIMARY.id, None, "cancelled", TokenUsage(10, 2), PRICE, 6_000, True, 0, "v-test"
    )
    assert gateway.calls == [("ana", 1_000)]
    assert gateway.closed == ["ana"]


async def test_hic_susmayan_model_de_durur() -> None:
    gateway = FakeGateway(ana=[step for _ in range(500) for step in (TextChunk("a"), 0.02)])

    async with asyncio.timeout(2):
        *chunks, last = await _run(gateway, cancellations=InMemoryCancellations(after=0.05))

    assert 0 < len(chunks) < 100
    assert isinstance(last, CompletionDone)
    assert last.finish_reason == "cancelled"
    assert gateway.closed == ["ana"]


async def test_metin_gelmeden_durdurulan_cevapta_yalnizca_giris_sayilir() -> None:
    gateway = FakeGateway(ana=[5.0, DONE])

    async with asyncio.timeout(2):
        (last,) = await _run(gateway, cancellations=InMemoryCancellations(after=0.05))

    assert _without_extra(last) == CompletionDone(
        PRIMARY.id, None, "cancelled", TokenUsage(10, 0), PRICE, 3_000, True, 0, "v-test"
    )


async def test_baslamadan_durdurulan_cevapta_model_hic_cagrilmaz() -> None:
    gateway = FakeGateway(ana=[DONE])

    (last,) = await _run(gateway, cancellations=InMemoryCancellations(after=0))

    assert _without_latency(last) == CompletionDone(
        PRIMARY.id, None, "cancelled", TokenUsage(0, 0), PRICE, 0, False, 0, "v-test"
    )
    assert gateway.calls == []


async def test_durdurulan_cevap_yedege_gecmez() -> None:
    class StopWhenPrimaryFails(InMemoryCancellations):
        async def requested(self, message_id: uuid.UUID) -> bool:
            return gateway.closed == ["ana"]

    gateway = FakeGateway(ana=[SILENT], yedek=[DONE])

    (last,) = await _run(gateway, cancellations=StopWhenPrimaryFails())

    # Denenen tek model ana modeldi. Onun tutarı cost'a değil platform giderine yazılır.
    assert _without_extra(last) == CompletionDone(
        PRIMARY.id, None, "cancelled", TokenUsage(0, 0), PRICE, 0, False, 0, "v-test"
    )
    assert gateway.calls == [("ana", 1_000)]


async def test_isarete_bakilamazsa_cevap_sonuna_kadar_uretilir(
    caplog: pytest.LogCaptureFixture,
) -> None:
    gateway = FakeGateway(ana=[TextChunk("Merhaba"), 0.1, DONE])

    *_, last = await _run(gateway, cancellations=InMemoryCancellations(available=False))

    assert isinstance(last, CompletionDone)
    assert last.finish_reason == "stop"
    # İşarete tekrar tekrar bakılır, hata yine de her cevapta bir kez yazılır.
    assert [r.message for r in caplog.records].count("cancellations.unavailable") == 1


async def test_gecici_hatada_ayni_model_bir_kez_daha_denenir() -> None:
    gateway = FakeGateway(ana=[BUSY]).then(ana=[TextChunk("Merhaba"), DONE])

    *chunks, last = await _run(gateway)

    assert chunks == [TextChunk("Merhaba")]
    # Hız sınırına takılan deneme ücretsizdir: 9 x 300 + 22 x 1.500.
    assert _without_extra(last) == CompletionDone(
        PRIMARY.id, None, "stop", TokenUsage(9, 22), PRICE, 35_700, False, 0, "v-test"
    )
    assert gateway.calls == [("ana", 1_000), ("ana", 1_000)]


async def test_yedegi_olmayan_secimde_de_ayni_model_yeniden_denenir() -> None:
    gateway = FakeGateway(ana=[BUSY]).then(ana=[DONE])

    (last,) = await _run(gateway, _request(fallback=None))

    assert isinstance(last, CompletionDone)
    assert gateway.calls == [("ana", 1_000)] * 2


async def test_hata_surerse_yedek_de_iki_kez_denenir() -> None:
    gateway = FakeGateway(ana=[BUSY], yedek=[BUSY])

    (last,) = await _run(gateway)

    assert _without_extra(last) == CompletionFailed(
        FALLBACK.id, PRIMARY.id, "provider_error", None, None, 0, False, 0, "v-test"
    )
    assert gateway.calls == [("ana", 1_000)] * 2 + [("yedek", 400)] * 2


@pytest.mark.parametrize("kind", ["interrupted", "key_rejected", "model_refused", "circuit_open"])
async def test_diger_hatalarda_ayni_model_denenmez_yedege_gecilir(kind: ProviderErrorKind) -> None:
    gateway = FakeGateway(ana=[ProviderError("x", kind)], yedek=[DONE])

    (last,) = await _run(gateway)

    assert isinstance(last, CompletionDone)
    assert gateway.calls == [("ana", 1_000), ("yedek", 400)]


async def test_reddedilen_istek_ne_tekrar_denenir_ne_yedege_gider() -> None:
    gateway = FakeGateway(ana=[ProviderError("400", "rejected", may_be_billed=False)], yedek=[DONE])

    (last,) = await _run(gateway)

    assert _without_latency(last) == CompletionFailed(
        PRIMARY.id, None, "provider_error", None, None, 0, False, 0, "v-test"
    )
    assert gateway.calls == [("ana", 1_000)]


async def test_metin_basladiysa_gecici_hatada_da_tekrar_denenmez() -> None:
    gateway = FakeGateway(ana=[TextChunk("Merhaba!"), BUSY], yedek=[DONE])

    *_, last = await _run(gateway)

    assert isinstance(last, CompletionFailed)
    assert gateway.calls == [("ana", 1_000)]


async def test_beklerken_durdurulan_cevap_ucretsiz_biter() -> None:
    gateway = FakeGateway(ana=[BUSY], yedek=[DONE])

    async with asyncio.timeout(2):
        (last,) = await _run(
            gateway, cancellations=InMemoryCancellations(after=0.05), retry_delay=5
        )

    assert _without_latency(last) == CompletionDone(
        PRIMARY.id, None, "cancelled", TokenUsage(0, 0), PRICE, 0, False, 0, "v-test"
    )
    assert gateway.calls == [("ana", 1_000)]


async def test_sure_beklerken_dolarsa_model_yeniden_cagrilmaz() -> None:
    gateway = FakeGateway(ana=[BUSY], yedek=[DONE])

    async with asyncio.timeout(2):
        (last,) = await _run(gateway, _request(seconds=0.05), retry_delay=5)

    assert _without_latency(last) == CompletionFailed(
        PRIMARY.id, None, "timeout", None, None, 0, False, 0, "v-test"
    )
    assert gateway.calls == [("ana", 1_000)]


@pytest.mark.parametrize(
    ("kind", "level"), [("key_rejected", logging.ERROR), ("interrupted", logging.WARNING)]
)
async def test_yanlis_ayar_loga_hata_olarak_yazilir(
    caplog: pytest.LogCaptureFixture, kind: ProviderErrorKind, level: int
) -> None:
    await _run(FakeGateway(ana=[ProviderError("x", kind)], yedek=[DONE]))

    (record,) = [r for r in caplog.records if r.message == "completion.attempt_failed"]
    assert record.levelno == level


def test_tekrar_bekleme_suresi_sozlesmedeki_aralikta() -> None:
    delays = [random_retry_delay() for _ in range(200)]

    assert 0.2 <= min(delays) < max(delays) <= 0.5


# Ek tutar. 40 baytlık soru 10 token sayılır: ana modelde 3.000, yedekte 1.000 eder.
# Düşünen model bu ayarda bugüne kadar ortalama 38 token düşünmüş.
THINKING = dataclasses.replace(
    PRIMARY,
    id=uuid.uuid4(),
    gateway_model_name="openai/gpt-6.1-terra",
    reasoning_effort="low",
    average_thinking=38,
)
NOT_THINKING = dataclasses.replace(PRIMARY, id=uuid.uuid4(), reasoning_effort="none")
CRASHED = ProviderError("500", "transient")


async def _run_model(
    model: CatalogModel, *script: StreamPart | ProviderError | float
) -> CompletionEvent:
    gateway = FakeGateway(**{model.gateway_model_name: list(script)})
    return (await _run(gateway, _request(model, None), models=[model]))[-1]


async def test_yedege_gecince_ilk_modelin_tutari_platform_gideri_olur() -> None:
    gateway = FakeGateway(ana=[SILENT], yedek=[DONE])

    (last,) = await _run(gateway)

    # Susan ana modelin girişi 10 x 300. Düşünme ayarı belli değil, o kısım bilinmiyor.
    notes = ("no_usage_reported", "failed_attempt", "cost_unknown")
    assert _extra(last) == (5_300, 3_000, notes)


async def test_susma_siniri_sirada_baska_model_varken_kisadir() -> None:
    gateway = FakeGateway(ana=[BUSY], yedek=[SILENT])

    await _run(gateway)

    # Aynı modelin ikinci denemesinde de yedek hâlâ sıradadır.
    assert gateway.silences == [("ana", 30), ("ana", 30), ("yedek", None)]


async def test_yedegi_olmayan_secimde_susan_model_uzun_beklenir() -> None:
    gateway = FakeGateway(ana=[DONE])

    await _run(gateway, _request(fallback=None))

    assert gateway.silences == [("ana", None)]


async def test_yedek_de_hata_verirse_iki_modelin_tutari_ayri_durur() -> None:
    (last,) = await _run(FakeGateway(ana=[CRASHED], yedek=[CRASHED]))

    assert isinstance(last, CompletionFailed)
    # Ana model iki kez 3.000, yedek iki kez 1.000.
    assert (last.platform_cost, last.fallback_from_cost) == (8_000, 6_000)


async def test_yedek_yarida_koparsa_ilk_modelin_tutari_ayri_durur() -> None:
    cut = ProviderError("stream_error", "interrupted")

    *_, last = await _run(FakeGateway(ana=[SILENT], yedek=[TextChunk("Merhaba!"), cut]))

    assert isinstance(last, CompletionFailed)
    assert last.model_id == FALLBACK.id
    assert last.cost > 0
    assert last.fallback_from_cost == last.platform_cost == 3_000


async def test_yedege_gecilmediyse_tutar_bolunmez() -> None:
    (last,) = await _run(FakeGateway(ana=[CRASHED]), _request(fallback=None))

    assert isinstance(last, CompletionFailed)
    assert (last.platform_cost, last.fallback_from_cost) == (6_000, 0)


async def test_yedek_cagrilmadan_sure_dolarsa_tutar_ilk_modelindir() -> None:
    class Slow(FakeGateway):
        async def stream(self, *args: Any) -> AsyncGenerator[StreamPart]:
            # Olay döngüsü takılınca süre sınırı ancak yedeğe geçerken görülür.
            time.sleep(0.06)  # noqa: ASYNC251
            async for part in super().stream(*args):
                yield part

    (last,) = await _run(Slow(ana=[SILENT], yedek=[DONE]), _request(seconds=0.05))

    assert isinstance(last, CompletionFailed)
    assert (last.code, last.model_id) == ("timeout", FALLBACK.id)
    assert last.fallback_from_cost == last.platform_cost == 3_000


async def test_yedege_gecmeden_durdurulan_cevapta_tutar_bolunmez() -> None:
    gateway = FakeGateway(ana=[SILENT], yedek=[DONE])

    class StoppedAfterFirst(InMemoryCancellations):
        async def requested(self, message_id: uuid.UUID) -> bool:
            return bool(gateway.calls)

    (last,) = await _run(gateway, cancellations=StoppedAfterFirst())

    assert isinstance(last, CompletionDone)
    assert gateway.calls == [("ana", 1_000)]
    assert (last.model_id, last.fallback_from_model_id) == (PRIMARY.id, None)
    assert (last.platform_cost, last.fallback_from_cost) == (3_000, 0)


async def test_islenmeden_reddedilen_deneme_ucretsizdir() -> None:
    gateway = FakeGateway(ana=[BUSY]).then(ana=[DONE])

    (last,) = await _run(gateway)

    assert _extra(last) == (35_700, 0, ("failed_attempt",))


async def test_coken_saglayicida_yalnizca_giris_sayilir_ve_her_deneme_eklenir() -> None:
    gateway = FakeGateway(ana=[CRASHED], yedek=[CRASHED])

    (last,) = await _run(gateway)

    # Ana model iki kez 3.000, yedek iki kez 1.000. Çökme düşünmeden önce sayılır.
    assert _extra(last) == (0, 8_000, ("no_usage_reported", "failed_attempt"))


async def test_tek_denemelik_hata_yeniden_deneme_sayilmaz() -> None:
    last = await _run_model(NOT_THINKING, SILENT)

    assert _extra(last) == (0, 3_000, ("no_usage_reported",))


async def test_susan_dusunen_modelin_dusunmesi_de_sayilir() -> None:
    last = await _run_model(THINKING, SILENT)

    # Terra low cevap başına ortalama 38 token düşünür: 3.000 + 38 x 1.500.
    assert _extra(last) == (0, 60_000, ("hidden_thinking", "no_usage_reported"))


async def test_yarida_kopan_cevabin_girisi_iki_kez_sayilmaz() -> None:
    last = await _run_model(THINKING, TextChunk("Merhaba!"), SILENT)

    assert _extra(last) == (6_000, 57_000, ("counted_text", "hidden_thinking"))


async def test_sayilar_gelmeden_biten_cevapta_da_dusunme_eklenir() -> None:
    last = await _run_model(THINKING, TextChunk("Merhaba!"), Finished("stop", None))

    assert _extra(last) == (6_000, 57_000, ("counted_text", "hidden_thinking"))


@pytest.mark.parametrize(
    ("model", "extra", "notes"),
    [
        (THINKING, 57_000, ("counted_text", "hidden_thinking")),
        (NOT_THINKING, 0, ("counted_text",)),
        # Ayar yazmıyor, model düşünmüş olabilir. Tutar uydurulmaz.
        (PRIMARY, 0, ("counted_text", "cost_unknown")),
    ],
)
async def test_durdurulan_cevapta_dusunme_kullaniciya_yazilmaz(
    model: CatalogModel, extra: int, notes: tuple[str, ...]
) -> None:
    script: Script = [TextChunk("Merhaba!"), 5.0]
    gateway = FakeGateway(**{model.gateway_model_name: script})

    async with asyncio.timeout(2):
        *_, last = await _run(
            gateway,
            _request(model, None),
            models=[model],
            cancellations=InMemoryCancellations(after=0.05),
        )

    assert _extra(last) == (6_000, extra, notes)


async def test_dusunme_tahmini_cevap_sinirini_asmaz() -> None:
    short = dataclasses.replace(THINKING, id=uuid.uuid4(), max_output_tokens=12)

    last = await _run_model(short, TextChunk("Merhaba!"), SILENT)

    # Sınır 12 token, 2'si metne gitti. Düşünmeye en fazla 10 kalır.
    assert _extra(last) == (6_000, 15_000, ("counted_text", "hidden_thinking"))


async def test_uzun_giriste_ek_tutar_da_zamli_fiyatla_hesaplanir() -> None:
    long_price = dataclasses.replace(
        PRICE, long_input=LongInputPrice(9, 600_000_000, 3_000_000_000, None, None)
    )
    model = dataclasses.replace(THINKING, id=uuid.uuid4(), prices=(long_price,))

    last = await _run_model(model, SILENT)

    # 10 x 600 + 38 x 3.000.
    assert _extra(last) == (0, 120_000, ("hidden_thinking", "no_usage_reported"))


async def test_hic_cagrilmayan_modele_tutar_yazilmaz() -> None:
    (last,) = await _run(FakeGateway(ana=[DONE]), _request(seconds=0))

    assert _extra(last) == (0, 0, ())


async def test_beklerken_durdurulan_cevap_onceki_denemenin_tutarini_tasir() -> None:
    gateway = FakeGateway(ana=[CRASHED], yedek=[DONE])

    async with asyncio.timeout(2):
        (last,) = await _run(
            gateway, cancellations=InMemoryCancellations(after=0.05), retry_delay=5
        )

    # İkinci deneme hiç başlamadı.
    assert _extra(last) == (0, 3_000, ("no_usage_reported",))


@pytest.mark.parametrize(
    ("effort", "reasoning", "notes"),
    [("low", 20, ()), ("low", None, ("cost_unknown",)), ("none", None, ()), (None, None, ())],
)
async def test_dusunen_model_dusunme_sayisini_bildirmezse_tutar_kesin_sayilmaz(
    effort: ReasoningEffort | None, reasoning: int | None, notes: tuple[str, ...]
) -> None:
    model = dataclasses.replace(PRIMARY, id=uuid.uuid4(), reasoning_effort=effort)

    last = await _run_model(model, Finished("stop", TokenUsage(9, 22, reasoning_tokens=reasoning)))

    assert _extra(last) == (35_700, 0, notes)


@pytest.mark.parametrize(
    ("model", "extra", "notes"),
    [
        (THINKING, 57_000, ("counted_text", "hidden_thinking")),
        (NOT_THINKING, 0, ("counted_text",)),
        (PRIMARY, 0, ("counted_text", "cost_unknown")),
    ],
)
async def test_litellmin_saydigi_cevap_kesin_gorunmez(
    model: CatalogModel, extra: int, notes: tuple[str, ...]
) -> None:
    last = await _run_model(model, Finished("stop", TokenUsage(9, 22, counted_by_gateway=True)))

    # LiteLLM'in sayısı kullanılır: 9 x 300 + 22 x 1.500. Düşünme onda yoktur.
    assert _extra(last) == (35_700, extra, notes)
    assert isinstance(last, CompletionDone)
    assert (last.usage.output_tokens, last.usage_estimated) == (22, True)


async def test_harcama_istekten_once_ve_cevap_bitince_yazilir() -> None:
    spendings = InMemorySpendings()
    saved_at_call: list[int] = []

    class Gateway(FakeGateway):
        def stream(self, *args: Any) -> AsyncGenerator[StreamPart]:
            saved_at_call.append(len(spendings.saved))
            return super().stream(*args)

    script: Script = [TextChunk("Mer"), DONE]
    gateway = Gateway(**{THINKING.gateway_model_name: script})

    *_, last = await _run(gateway, _request(THINKING, None), models=[THINKING], spendings=spendings)

    running, finished = spendings.saved
    assert saved_at_call == [1]
    # Servis şimdi çökse kalacak tutar: giriş 3.000 ve ortalama düşünme 38 x 1.500.
    assert (running.state, running.cost, running.platform_cost) == ("running", 0, 60_000)
    assert running.cost_notes == ("hidden_thinking", "no_usage_reported", "cost_unknown")
    assert (running.model_id, running.input_tokens) == (THINKING.id, None)
    assert isinstance(last, CompletionDone)
    assert finished == CompletionSpending.of(last)
    assert (finished.state, finished.cost, finished.output_tokens) == ("finished", 35_700, 22)


async def test_sonuc_chate_gitmeden_once_yazilir() -> None:
    spendings = InMemorySpendings()
    create = CreateCompletion(
        InMemoryCatalog(PRIMARY),
        InMemoryClaims(),
        InMemoryCancellations(),
        spendings,
        InMemoryThinkingCounts(),
        FakeGateway(ana=[DONE]),
        FixedPrompt(PROMPT),
        no_keys(),
        clock=lambda: NOW,
    )
    completion = await create(_request())

    async with aclosing(completion.events()) as events:
        # chat bu olayı alırken bağlantı koparsa harcama yine kayıtta olur.
        assert isinstance(await anext(events), CompletionDone)
        assert spendings.saved[-1].state == "finished"


async def test_yeniden_denemede_onceki_tutar_kayitta_kalir_ve_iki_kez_sayilmaz() -> None:
    spendings = InMemorySpendings()

    (last,) = await _run(FakeGateway(ana=[CRASHED], yedek=[DONE]), spendings=spendings)

    # Her kayıt, bitmiş denemeleri ve süren denemenin girişini taşır: ana 3.000, yedek 1.000.
    assert [(s.state, s.platform_cost) for s in spendings.saved] == [
        ("running", 3_000),
        ("running", 6_000),
        ("running", 7_000),
        ("finished", 6_000),
    ]
    assert spendings.saved[2].fallback_from_model_id == PRIMARY.id
    # Yedek sürerken servis çökse de ilk modelin 6.000'i kendi adıyla kalır.
    assert [s.fallback_from_cost for s in spendings.saved] == [0, 0, 6_000, 6_000]
    assert "failed_attempt" in spendings.saved[1].cost_notes
    assert _extra(last)[1] == 6_000


async def test_harcama_yazilamazsa_cevap_yine_uretilir(caplog: pytest.LogCaptureFixture) -> None:
    (last,) = await _run(FakeGateway(ana=[DONE]), spendings=InMemorySpendings(available=False))

    assert isinstance(last, CompletionDone)
    assert "spending.not_saved" in [record.message for record in caplog.records]


@asynccontextmanager
async def _interrupted(
    script: Script, spendings: InMemorySpendings, model: CatalogModel, **options: Any
) -> AsyncIterator[tuple[CreateCompletion, asyncio.Task[None]]]:
    """Cevabı okuyan görevi verir. Test onu iptal eder, sonra yazmanın bitmesi beklenir."""
    create = CreateCompletion(
        InMemoryCatalog(model),
        InMemoryClaims(),
        InMemoryCancellations(),
        spendings,
        InMemoryThinkingCounts(),
        FakeGateway(**{model.gateway_model_name: script}),
        FixedPrompt(PROMPT),
        no_keys(),
        clock=lambda: NOW,
        **options,
    )
    completion = await create(_request(model, None))

    async def read() -> None:
        async with aclosing(completion.events()) as events:
            async for _ in events:
                pass

    task = asyncio.create_task(read())
    await asyncio.sleep(0.05)
    yield create, task
    await create.close(1)


async def _cancel(task: asyncio.Task[None]) -> None:
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_baglanti_koparsa_o_ana_kadarki_tutar_yazilir() -> None:
    spendings = InMemorySpendings()

    async with _interrupted([TextChunk("Merh"), 5.0, DONE], spendings, THINKING) as (_, task):
        await _cancel(task)

    last = spendings.saved[-1]
    # Giriş 3.000, 4 bayt metin bir token sayılır ve 1.500 tutar. Düşünme 38 x 1.500.
    assert (last.state, last.cost, last.platform_cost) == ("finished", 4_500, 57_000)
    assert last.cost_notes == ("counted_text", "hidden_thinking")
    assert last.usage_estimated


async def test_metin_gelmeden_koparsa_tutar_platform_gideridir() -> None:
    spendings = InMemorySpendings()

    async with _interrupted([5.0, DONE], spendings, THINKING) as (_, task):
        await _cancel(task)

    last = spendings.saved[-1]
    assert (last.state, last.cost, last.platform_cost) == ("finished", 0, 60_000)
    assert last.cost_notes == ("hidden_thinking", "no_usage_reported")


async def test_yeniden_denemeyi_beklerken_koparsa_biten_deneme_iki_kez_sayilmaz() -> None:
    spendings = InMemorySpendings()

    async with _interrupted([CRASHED], spendings, PRIMARY, retry_delay=lambda: 5.0) as (_, task):
        await _cancel(task)

    last = spendings.saved[-1]
    assert (last.state, last.cost, last.platform_cost) == ("finished", 0, 3_000)


async def test_son_tutar_yazilirken_koparsa_yazma_tamamlanir() -> None:
    class SlowSpendings(InMemorySpendings):
        async def save(self, message_id: uuid.UUID, spending: CompletionSpending) -> None:
            if spending.state == "finished":
                await asyncio.sleep(0.2)
            await super().save(message_id, spending)

    spendings = SlowSpendings()

    async with _interrupted([DONE], spendings, THINKING) as (_, task):
        await _cancel(task)

    # Sağlayıcının bildirdiği kesin tutar kalır, tahminle değişmez.
    assert [(s.state, s.cost) for s in spendings.saved] == [("running", 0), ("finished", 35_700)]


async def test_kapanis_akan_cevabin_son_yazmasini_bekler_ama_takilmaz(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async with _interrupted([5.0, DONE], InMemorySpendings(), THINKING) as (create, task):
        started = time.monotonic()
        await create.close(0.05)
        assert time.monotonic() - started < 1
        await _cancel(task)

    assert "spending.not_finished" in [record.message for record in caplog.records]


async def test_cevap_akarken_kayit_yazilan_metnin_tutariyla_yenilenir() -> None:
    spendings = InMemorySpendings()
    script: Script = [TextChunk("Merh"), 5.0, DONE]

    async with _interrupted(script, spendings, THINKING, spending_refresh_seconds=0.01) as (
        _,
        task,
    ):
        # Servis şu an çökse kayıtta kalacak olan budur.
        started, current = spendings.saved
        await _cancel(task)

    assert (started.cost, started.platform_cost) == (0, 60_000)
    # Giriş 3.000, bir token metin 1.500. Düşünme 38 x 1.500.
    assert (current.state, current.cost, current.platform_cost) == ("running", 4_500, 57_000)
    assert current.cost_notes == ("counted_text", "hidden_thinking", "cost_unknown")
    assert (current.output_tokens, current.usage_estimated) == (1, True)
    # Metin ilerlemediği için yeniden yazılmadı. Son tutar aynı metni iki kez saymıyor.
    assert [(s.state, s.cost) for s in spendings.saved[2:]] == [("finished", 4_500)]


async def test_yeniden_denemeyi_beklerken_kayit_yenilenmez() -> None:
    spendings = InMemorySpendings()

    async with _interrupted(
        [CRASHED],
        spendings,
        PRIMARY,
        retry_delay=lambda: 5.0,
        spending_refresh_seconds=0.01,
    ) as (_, task):
        # Biten deneme kayıtta zaten var, yenileme onu ikinci kez sayardı.
        assert [s.platform_cost for s in spendings.saved] == [3_000]
        await _cancel(task)


async def test_yavas_yenileme_son_tutarin_ustune_yazmaz() -> None:
    class SlowSpendings(InMemorySpendings):
        async def save(self, message_id: uuid.UUID, spending: CompletionSpending) -> None:
            if spending.state == "running" and spending.cost:
                await asyncio.sleep(0.2)
            await super().save(message_id, spending)

    spendings = SlowSpendings()
    script: Script = [TextChunk("Merh"), 5.0, DONE]

    async with _interrupted(script, spendings, THINKING, spending_refresh_seconds=0.01) as (
        _,
        task,
    ):
        await _cancel(task)

    assert [s.state for s in spendings.saved] == ["running", "running", "finished"]


# Aramalı ana model: bir arama 1.000.000. Arama bölümü olan promptun metni boştur, tahmine karışmaz.
SEARCHING = dataclasses.replace(
    _model("ana", dataclasses.replace(PRICE, web_search_per_call=1_000_000), 1_000),
    reasoning_effort="none",
    can_search=True,
)
SEARCH_PROMPT = SystemPrompt("v3", "Kısa yaz.", "Bugün {tarih}.")
STARTED = SearchStep("started")
SEARCHED = SearchStep("done", is_billed=True)
SOURCE = WebSource("https://a.com", "A")


async def _search(gateway: FakeGateway, **options: Any) -> list[CompletionEvent]:
    request = dataclasses.replace(_request(SEARCHING), web_search=True)
    options = {"system_prompt": SEARCH_PROMPT} | options
    return await _run(gateway, request, models=[SEARCHING, FALLBACK], **options)


async def test_aramali_cevap_arama_bolumuyle_istenir_ve_kaynaklariyla_biter() -> None:
    usage = TokenUsage(9, 22, web_search_calls=1)
    other = WebSource("https://b.com", "B")
    text = TextChunk("Mer")
    gateway = FakeGateway(
        ana=[STARTED, SEARCHED, text, SOURCE, other, SOURCE, Finished("stop", usage)]
    )

    *events, last = await _search(gateway)

    assert events == [STARTED, SEARCHED, text]
    assert gateway.system_prompts == ["Kısa yaz.\n\nBugün 14 Aralık 2026 Pazartesi."]
    assert gateway.max_searches == [2]
    assert isinstance(last, CompletionDone)
    assert last.sources == (SOURCE, other)
    # Token'lar 35.700, bir arama 1.000.000.
    assert (last.cost, last.platform_cost, last.cost_notes) == (1_035_700, 0, ())
    assert last.search == SearchSpending(1, 1_000_000, 1_000_000)
    assert last.system_prompt_version == "v3+search"


@pytest.mark.parametrize(
    ("gateway_cost", "is_logged"), [(None, False), (1_085_000, False), (1_100_000, True)]
)
async def test_tutarim_litellmden_yuzde_bes_ayrilirsa_loga_yazilir(
    caplog: pytest.LogCaptureFixture, gateway_cost: int | None, is_logged: bool
) -> None:
    done = Finished("stop", TokenUsage(9, 22, web_search_calls=1), gateway_cost)

    *_, last = await _search(FakeGateway(ana=[STARTED, SEARCHED, TextChunk("Mer"), done]))

    # Kayda benim hesabım girer.
    assert isinstance(last, CompletionDone)
    assert last.cost == 1_035_700
    logged = [r for r in caplog.records if r.message == "completion.cost_mismatch"]
    assert [vars(r)["gateway_cost"] for r in logged] == ([gateway_cost] if is_logged else [])


async def test_arama_acikken_model_aramazsa_arama_ucreti_yazilmaz() -> None:
    *_, last = await _search(FakeGateway(ana=[DONE]))

    assert isinstance(last, CompletionDone)
    assert (last.cost, last.search) == (35_700, SearchSpending())
    assert last.system_prompt_version == "v3+search"


async def test_secimde_arama_yoksa_model_arayamaz() -> None:
    gateway = FakeGateway(ana=[DONE])

    (last,) = await _run(
        gateway, _request(SEARCHING), models=[SEARCHING], system_prompt=SEARCH_PROMPT
    )

    assert isinstance(last, CompletionDone)
    assert (gateway.max_searches, gateway.system_prompts) == ([0], ["Kısa yaz."])
    assert last.system_prompt_version == "v3"


async def test_arama_bolumu_araya_giren_yayinla_kalkarsa_aranmaz() -> None:
    gateway = FakeGateway(ana=[DONE])

    await _search(gateway, system_prompt=SystemPrompt("v4", "Kısa yaz."))

    assert gateway.max_searches == [0]


async def test_aramayi_bilmeyen_yedek_arama_bolumunu_almaz() -> None:
    gateway = FakeGateway(ana=[BUSY], yedek=[DONE])

    *_, last = await _search(gateway)

    assert gateway.system_prompts[-1] == "Kısa yaz."
    assert gateway.max_searches == [2, 2, 0]
    assert isinstance(last, CompletionDone)
    assert last.system_prompt_version == "v3"


@pytest.mark.parametrize("step", [STARTED, SEARCHED], ids=["baslayan", "biten"])
async def test_arama_basladiktan_sonra_hicbir_model_yeniden_denenmez(step: SearchStep) -> None:
    gateway = FakeGateway(ana=[STARTED, step, BUSY], yedek=[DONE])

    *_, last = await _search(gateway)

    assert isinstance(last, CompletionFailed)
    assert [name for name, _ in gateway.calls] == ["ana"]


async def test_metinden_once_kopan_cevapta_biten_aramanin_ucreti_kayda_girer() -> None:
    gateway = FakeGateway(ana=[STARTED, SEARCHED, SILENT])

    *_, last = await _search(gateway)

    assert isinstance(last, CompletionFailed)
    assert (last.usage, last.price) == (None, None)
    assert (last.cost, last.search) == (1_000_000, SearchSpending(1, 1_000_000, 1_000_000))
    # Giriş: 40 baytlık soru ve 45 baytlık prompt 21 token. Aracın 4.400, aramanın 4.000 token'ı.
    # 8.421 x 300.
    assert last.platform_cost == 2_526_300


async def test_bitmeyen_aramanin_ucretini_kullanici_odemez() -> None:
    gateway = FakeGateway(ana=[TextChunk("Merhaba!"), STARTED, SILENT])

    *_, last = await _search(gateway)

    assert isinstance(last, CompletionFailed)
    # 21 giriş ve 2 çıkış: 6.300 + 3.000. Aracın 4.400 x 300'ü ve aramanın ücreti ek tutardadır.
    assert (last.cost, last.search) == (9_300, SearchSpending())
    assert last.platform_cost == 2_320_000
    assert last.cost_notes == ("counted_text", "cost_unknown")


async def test_durdurulan_cevapta_yapilmis_arama_ucretlidir() -> None:
    gateway = FakeGateway(ana=[STARTED, SEARCHED, TextChunk("Merhaba!"), SOURCE, 5.0, DONE])

    async with asyncio.timeout(2):
        *_, last = await _search(gateway, cancellations=InMemoryCancellations(after=0.05))

    assert isinstance(last, CompletionDone)
    assert (last.finish_reason, last.sources) == ("cancelled", (SOURCE,))
    assert (last.cost, last.search.calls) == (1_009_300, 1)
    assert last.usage_estimated


async def test_servis_cokerse_kayitta_yapilmis_arama_kalir() -> None:
    spendings = InMemorySpendings()
    create = CreateCompletion(
        InMemoryCatalog(SEARCHING),
        InMemoryClaims(),
        InMemoryCancellations(),
        spendings,
        InMemoryThinkingCounts(),
        FakeGateway(ana=[STARTED, SEARCHED, 0.1, DONE]),
        FixedPrompt(SEARCH_PROMPT),
        no_keys(),
        clock=lambda: NOW,
        spending_refresh_seconds=0.01,
    )
    completion = await create(dataclasses.replace(_request(SEARCHING, None), web_search=True))
    async with aclosing(completion.events()) as events:
        async for _ in events:
            pass

    running = [saved for saved in spendings.saved if saved.state == "running"][-1]
    assert (running.web_search_calls, running.web_search_cost, running.cost) == (
        *(1, 1_000_000),
        1_000_000,
    )


def _claude(write: int | None, long_write: int | None = 1) -> CatalogModel:
    long_input = LongInputPrice(200_000, 1, 1, 1, long_write)
    price = dataclasses.replace(PRICE, cache_write_per_mtok=write, long_input=long_input)
    return dataclasses.replace(_model("ana", price, 1_000), provider="anthropic")


@pytest.mark.parametrize(
    ("model", "marked"),
    [
        pytest.param(_claude(1), True, id="claude"),
        pytest.param(_claude(None), False, id="yazma_fiyati_yok"),
        pytest.param(_claude(1, None), False, id="uzun_giriste_yazma_fiyati_yok"),
        pytest.param(dataclasses.replace(_claude(1), provider="google"), False, id="baska_firma"),
    ],
)
async def test_onbellek_isareti_yalnizca_fiyati_bilinen_claudea_gider(
    model: CatalogModel, marked: bool
) -> None:
    gateway = FakeGateway(ana=[SILENT], yedek=[DONE])

    await _run(gateway, _request(model), models=[model, FALLBACK])

    # Yedek başka firmadansa işaret ona gitmez.
    assert gateway.cached == [("ana", marked), ("yedek", False)]


async def test_ozet_modele_ilk_sorunun_basinda_gider() -> None:
    gateway = FakeGateway(ana=[TextChunk("Merhaba!"), DONE])

    await _run(gateway, dataclasses.replace(_request(), summary="Logo yeşil olacak."))

    ((message,),) = gateway.messages
    assert "Logo yeşil olacak." in message.text
    assert message.text.endswith("a" * 40)


async def test_gorseli_goren_modele_gorsel_goremeyen_yedege_not_gider() -> None:
    seeing = dataclasses.replace(PRIMARY, provider="openai", has_vision=True)
    photo = InputImage(512, 512, "image/png", "QUJD")
    message = ChatMessage("user", "a" * 40, (photo,))
    request = dataclasses.replace(_request(), messages=[message])
    gateway = FakeGateway(ana=[SILENT], yedek=[TextChunk("Selam"), DONE])

    await _run(gateway, request, (seeing, FALLBACK))

    assert gateway.messages == [
        [message],
        [ChatMessage("user", f"{'a' * 40}\n\n{UNSEEN_NOTE}")],
    ]


async def test_yarida_kesilen_cevapta_gorselin_tokeni_de_sayilir() -> None:
    seeing = dataclasses.replace(PRIMARY, provider="openai", has_vision=True)
    photo = InputImage(512, 512, "image/png", "QUJD")
    messages = [ChatMessage("user", "a" * 40, (photo,))]
    gateway = FakeGateway(ana=[TextChunk("Merhaba!"), ProviderError("stream_error", "interrupted")])

    *_, last = await _run(
        gateway, dataclasses.replace(_request(), messages=messages), (seeing, FALLBACK)
    )

    assert isinstance(last, CompletionFailed)
    # Metin 10, görsel 307.
    assert last.usage == TokenUsage(317, 2)


async def test_ortalamasi_olmayan_modelin_dusunmesine_tutar_uydurulmaz() -> None:
    model = dataclasses.replace(THINKING, id=uuid.uuid4(), average_thinking=None)

    last = await _run_model(model, TextChunk("Merhaba!"), SILENT)

    assert _extra(last) == (6_000, 0, ("counted_text", "cost_unknown"))


def _thought(tokens: int | None, reason: FinishReason = "stop") -> Finished:
    return Finished(reason, TokenUsage(9, 22, reasoning_tokens=tokens))


async def _counted(
    model: CatalogModel, *script: StreamPart | ProviderError | float
) -> list[tuple[uuid.UUID, ReasoningEffort, int]]:
    counts = InMemoryThinkingCounts()
    gateway = FakeGateway(**{model.gateway_model_name: list(script)})
    await _run(gateway, _request(model, None), models=[model], thinking=counts)
    await asyncio.sleep(0.01)
    return counts.saved


@pytest.mark.parametrize("finish", [_thought(15), _thought(0), _thought(15, "length")])
async def test_biten_cevabin_dusunmesi_sayilir(finish: Finished) -> None:
    assert finish.usage is not None

    counted = await _counted(THINKING, TextChunk("Merhaba!"), finish)

    assert counted == [(THINKING.id, "low", finish.usage.reasoning_tokens)]


@pytest.mark.parametrize(
    "script",
    [
        [_thought(None)],
        [TextChunk("Merhaba!"), Finished("stop", None)],
        [TextChunk("Merhaba!"), SILENT],
    ],
)
async def test_dusunmesi_bilinmeyen_cevap_sayilmaz(script: Script) -> None:
    assert await _counted(THINKING, *script) == []


@pytest.mark.parametrize("effort", ["none", None])
async def test_dusunmeyen_ya_da_ayari_bos_model_sayilmaz(effort: ReasoningEffort | None) -> None:
    model = dataclasses.replace(PRIMARY, id=uuid.uuid4(), reasoning_effort=effort)

    assert await _counted(model, _thought(0)) == []


async def test_yedegin_dusunmesi_yedege_yazilir() -> None:
    fallback = dataclasses.replace(FALLBACK, id=uuid.uuid4(), reasoning_effort="medium")
    counts = InMemoryThinkingCounts()

    scripts: dict[str, Script] = {THINKING.gateway_model_name: [SILENT], "yedek": [_thought(40)]}

    await _run(
        FakeGateway(**scripts),
        _request(THINKING, fallback),
        models=[THINKING, fallback],
        thinking=counts,
    )
    await asyncio.sleep(0.01)

    assert counts.saved == [(fallback.id, "medium", 40)]


async def test_dusunme_yazilamazsa_cevap_yine_biter(caplog: pytest.LogCaptureFixture) -> None:
    counts = InMemoryThinkingCounts(error=ThinkingCountsUnavailableError("OperationalError"))
    script: Script = [_thought(15)]
    gateway = FakeGateway(**{THINKING.gateway_model_name: script})

    (last,) = await _run(gateway, _request(THINKING, None), models=[THINKING], thinking=counts)
    await asyncio.sleep(0.01)

    assert isinstance(last, CompletionDone)
    assert "thinking.not_saved" in [record.message for record in caplog.records]


def _creating(counts: InMemoryThinkingCounts) -> CreateCompletion:
    script: Script = [_thought(15)]
    return CreateCompletion(
        InMemoryCatalog(THINKING),
        InMemoryClaims(),
        InMemoryCancellations(),
        InMemorySpendings(),
        counts,
        FakeGateway(**{THINKING.gateway_model_name: script}),
        FixedPrompt(PROMPT),
        no_keys(),
        clock=lambda: NOW,
    )


async def _read(create: CreateCompletion) -> None:
    completion = await create(_request(THINKING, None))
    async with aclosing(completion.events()) as events:
        assert isinstance([event async for event in events][-1], CompletionDone)


async def test_yavas_yazma_cevabi_bekletmez_kapanista_tamamlanir() -> None:
    counts = InMemoryThinkingCounts(seconds=0.3)
    create = _creating(counts)

    async with asyncio.timeout(0.2):
        await _read(create)
    assert counts.saved == []

    await create.close(5)
    assert counts.saved == [(THINKING.id, "low", 15)]


async def test_kapanis_asili_kalan_dusunme_kaydini_sonsuza_kadar_beklemez(
    caplog: pytest.LogCaptureFixture,
) -> None:
    create = _creating(InMemoryThinkingCounts(seconds=30))
    await _read(create)

    async with asyncio.timeout(1):
        await create.close(0.05)

    assert "thinking.not_finished" in [record.message for record in caplog.records]
