"""Sohbetin anahtarı ve anahtar çalışmayınca sıradakine geçiş."""

import logging
import uuid
from collections import Counter
from collections.abc import AsyncGenerator, Sequence
from contextlib import aclosing
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fake_provider_keys import InMemoryKeys, InMemoryRests

from model_service.adapters.try_events import tried_payload
from model_service.application.choose_key import KeyChooser
from model_service.application.create_completion import (
    CompletionRequest,
    CreateCompletion,
)
from model_service.domain.completion import (
    CompletionDone,
    CompletionFailed,
    Finished,
    ProviderError,
    StreamPart,
    TextChunk,
)
from model_service.domain.key_choice import key_routes
from model_service.domain.message import ChatMessage
from model_service.domain.model_try import ModelTry
from model_service.domain.pricing import TokenPrice
from model_service.domain.provider_key import KeyProvider, KeySlot, SavedKey
from model_service.domain.selection import (
    CatalogModel,
    ReasoningEffort,
    RoutingRule,
    RoutingUnavailableError,
)
from model_service.domain.spending import CompletionSpending
from model_service.domain.system_prompt import SystemPrompt
from model_service.domain.usage import TokenUsage

pytestmark = pytest.mark.anyio
NOW = datetime(2026, 12, 25, 9, 0, tzinfo=UTC)
DONE = Finished("stop", TokenUsage(9, 22))
BAD_KEY = ProviderError("401", "key_rejected", may_be_billed=False)
NOT_OPENED = ProviderError("403", "model_refused", may_be_billed=False)
BUSY = ProviderError("429", "transient", may_be_billed=False)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _model(name: str, provider: str = "openai") -> CatalogModel:
    price = TokenPrice(300_000_000, 1_500_000_000, None, None, NOW)
    return CatalogModel(
        uuid.uuid4(), provider, "text", "active", name, 100_000, 1_000, None, (price,)
    )


def _key(
    number: int, provider: KeyProvider = "openai", *, is_active: bool = True
) -> tuple[KeySlot, SavedKey]:
    return KeySlot(provider, number), SavedKey(uuid.uuid4(), f"Hesap {number}", None, is_active)


MODEL = _model("openai/gpt-7")
OTHER = _model("claude-9", "anthropic")
FIRST, SECOND, THIRD = _key(1), _key(2), _key(3)


def test_ayni_sohbet_hep_ayni_anahtari_kullanir() -> None:
    keys = dict([FIRST, SECOND, THIRD])
    # Kayıtların geliş sırası sonucu değiştirmez.
    shuffled = dict([THIRD, FIRST, SECOND])
    for _ in range(50):
        conversation = uuid.uuid4()
        chosen = key_routes(keys, "openai/gpt-7", conversation)
        assert chosen == key_routes(shuffled, "openai/gpt-7", conversation)


def test_hesap_servisin_her_kopyasinda_ayni_sonucu_verir() -> None:
    """Formül değişirse süren bütün sohbetler anahtar ve önbellek değiştirir."""
    ids = [uuid.UUID(int=number) for number in (1, 2, 3)]
    keys = {
        KeySlot("openai", number): SavedKey(key_id, "", None, True)
        for number, key_id in enumerate(ids, start=1)
    }
    chosen = [key_routes(keys, "m", uuid.UUID(int=number))[0].key_id for number in range(10, 18)]
    assert [ids.index(key_id) + 1 for key_id in chosen if key_id] == [1, 2, 1, 3, 1, 1, 3, 3]


def test_sohbetler_anahtarlara_yayilir_ve_cikan_anahtar_digerlerini_oynatmaz() -> None:
    three, two = dict([FIRST, SECOND, THIRD]), dict([FIRST, SECOND])
    conversations = [uuid.uuid4() for _ in range(3_000)]
    before = [key_routes(three, "m", item)[0].key_id for item in conversations]
    after = [key_routes(two, "m", item)[0].key_id for item in conversations]

    assert all(800 < count < 1_200 for count in Counter(before).values())
    moved = [old for old, now in zip(before, after, strict=True) if old != now]
    assert set(moved) == {THIRD[1].id}


@pytest.mark.parametrize(
    ("provider", "name", "second"),
    [
        ("openai", "gpt-6-luna", "openai-2/gpt-6-luna"),
        ("openai", "openai/gpt-7", "openai-2/gpt-7"),
        ("google", "gemini/gemini-4", "gemini-2/gemini-4"),
    ],
)
def test_ikinci_anahtar_modelin_kendi_yuvadaki_adiyla_cagrilir(
    provider: KeyProvider, name: str, second: str
) -> None:
    keys = dict([_key(1, provider), _key(2, provider)])
    assert [route.gateway_model_name for route in key_routes(keys, name, None)] == [name, second]


class _Catalog:
    async def model(self, model_id: uuid.UUID) -> CatalogModel | None:
        return {MODEL.id: MODEL, OTHER.id: OTHER}.get(model_id)

    async def rule(self, task_type: str) -> RoutingRule | None:
        raise NotImplementedError


class _Records:
    """Mesaj, durdurma, harcama ve düşünme kayıtları. Bu testler onlara bakmaz."""

    async def claim(self, message_id: uuid.UUID) -> bool:
        return True

    async def request(self, message_id: uuid.UUID) -> None: ...

    async def requested(self, message_id: uuid.UUID) -> bool:
        return False

    async def save(self, message_id: uuid.UUID, spending: CompletionSpending) -> None: ...

    async def load(self, message_id: uuid.UUID) -> CompletionSpending | None: ...

    async def add(self, model_id: uuid.UUID, effort: ReasoningEffort, tokens: int) -> None: ...

    async def live(self) -> SystemPrompt | None:
        return SystemPrompt("v-test", "")


class _Gateway:
    """Her çağrıda sıradaki parçaları akıtır, çağrılan adları tutar."""

    def __init__(self, *scripts: list[StreamPart | ProviderError]) -> None:
        self._scripts = list(scripts)
        self.calls: list[str] = []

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
        self.calls.append(model)
        for part in self._scripts.pop(0):
            if isinstance(part, ProviderError):
                raise part
            yield part


async def _answer(
    gateway: _Gateway,
    keys: Sequence[tuple[KeySlot, SavedKey]],
    rests: InMemoryRests | None = None,
    fallback: CatalogModel | None = None,
) -> CompletionDone | CompletionFailed:
    records = _Records()
    create = CreateCompletion(
        _Catalog(),
        records,
        records,
        records,
        records,
        gateway,
        records,
        KeyChooser(InMemoryKeys(*keys), rests or InMemoryRests()),
        clock=lambda: NOW,
        retry_delay=lambda: 0,
    )
    request = CompletionRequest(
        message_id=uuid.uuid4(),
        messages=[ChatMessage("user", "Merhaba")],
        primary_model_id=MODEL.id,
        fallback_model_id=None if fallback is None else fallback.id,
        max_output_tokens=1_000,
        deadline_at=NOW + timedelta(minutes=1),
    )
    completion = await create(request)
    async with aclosing(completion.events()) as events:
        last = [event async for event in events][-1]
    assert isinstance(last, CompletionDone | CompletionFailed)
    return last


async def test_gecersiz_anahtarda_siradaki_denenir_ve_ilki_dinlenir(
    caplog: pytest.LogCaptureFixture,
) -> None:
    rests = InMemoryRests()
    gateway = _Gateway([BAD_KEY], [TextChunk("Merhaba"), DONE], [DONE])

    with caplog.at_level(logging.ERROR):
        done = await _answer(gateway, [FIRST, SECOND], rests)
        await _answer(gateway, [FIRST, SECOND], rests)

    # Aynı model cevapladı, yedeğe geçilmiş sayılmaz. Reddedilen denemenin gideri yoktur.
    assert isinstance(done, CompletionDone)
    assert (done.model_id, done.fallback_from_model_id) == (MODEL.id, None)
    assert (done.platform_cost, done.cost_notes) == (0, ("failed_attempt",))
    # İkinci mesaj dinlenen anahtara hiç gitmez.
    assert gateway.calls == ["openai/gpt-7", "openai-2/gpt-7", "openai-2/gpt-7"]
    assert rests.rests == [(FIRST[1].id, None)]
    assert "provider_key.rested" in caplog.messages


async def test_modeli_acmayan_anahtar_yalnizca_o_modelde_dinlenir() -> None:
    rests = InMemoryRests()
    await _answer(_Gateway([NOT_OPENED], [DONE]), [FIRST, SECOND], rests)

    assert rests.rests == [(FIRST[1].id, "gpt-7")]
    chooser = KeyChooser(InMemoryKeys(FIRST, SECOND), rests)
    assert [route.key_id for route in await chooser.routes(MODEL)] == [SECOND[1].id]
    other = await chooser.routes(_model("openai/gpt-8"))
    assert [route.key_id for route in other] == [FIRST[1].id, SECOND[1].id]


async def test_hiz_sinirinda_baska_anahtara_gecilmez() -> None:
    gateway = _Gateway([BUSY], [BUSY])

    assert isinstance(await _answer(gateway, [FIRST, SECOND]), CompletionFailed)
    assert gateway.calls == ["openai/gpt-7", "openai/gpt-7"]


async def test_cevap_basladiktan_sonra_anahtar_degismez() -> None:
    gateway = _Gateway([TextChunk("Mer"), BAD_KEY])

    assert isinstance(await _answer(gateway, [FIRST, SECOND]), CompletionFailed)
    assert gateway.calls == ["openai/gpt-7"]


async def test_bir_model_en_cok_iki_kez_yeniden_denenir() -> None:
    gateway = _Gateway([BAD_KEY], [BUSY], [BAD_KEY])

    assert isinstance(await _answer(gateway, [FIRST, SECOND, THIRD]), CompletionFailed)
    assert gateway.calls == ["openai/gpt-7", "openai-2/gpt-7", "openai-2/gpt-7"]


async def test_butun_anahtarlar_bozuksa_yedek_modele_gecilir() -> None:
    gateway = _Gateway([BAD_KEY], [BAD_KEY], [DONE])

    done = await _answer(gateway, [FIRST, SECOND, _key(2, "anthropic")], fallback=OTHER)

    assert (done.model_id, done.fallback_from_model_id) == (OTHER.id, MODEL.id)
    assert gateway.calls == ["openai/gpt-7", "openai-2/gpt-7", "anthropic-2/claude-9"]


async def test_hepsi_dinleniyorsa_ilki_yine_denenir() -> None:
    rests = InMemoryRests()
    rests.rests = [(FIRST[1].id, None), (SECOND[1].id, None)]
    gateway = _Gateway([DONE])

    assert isinstance(await _answer(gateway, [FIRST, SECOND], rests), CompletionDone)
    assert gateway.calls == ["openai/gpt-7"]


async def test_kapali_anahtar_kullanilmaz() -> None:
    gateway = _Gateway([DONE])
    await _answer(gateway, [_key(1, is_active=False), SECOND])
    assert gateway.calls == ["openai-2/gpt-7"]

    with pytest.raises(RoutingUnavailableError):
        await _answer(gateway, [_key(1, is_active=False)])


async def test_kaydi_olmayan_anahtar_bugunku_gibi_calisir() -> None:
    gateway = _Gateway([DONE])
    await _answer(gateway, [])
    assert gateway.calls == ["openai/gpt-7"]


async def test_her_denemenin_gideri_kendi_anahtarina_yazilir() -> None:
    silent = ProviderError("ReadTimeout", "interrupted")
    backup = _key(1, "anthropic")

    done = await _answer(_Gateway([silent], [DONE]), [FIRST, backup], fallback=OTHER)

    assert done.platform_cost > 0
    assert {item.key_id: item.cost for item in done.key_costs} == {
        FIRST[1].id: done.platform_cost,
        backup[1].id: done.cost,
    }


async def test_ucretsiz_reddedilen_anahtar_giderde_gorunmez() -> None:
    done = await _answer(_Gateway([BAD_KEY], [DONE]), [FIRST, SECOND])
    assert [(item.key_id, item.cost) for item in done.key_costs] == [(SECOND[1].id, done.cost)]


async def test_yarida_kalan_cevabin_gideri_de_anahtarina_yazilir() -> None:
    cut: list[StreamPart | ProviderError] = [
        TextChunk("Merhaba"),
        ProviderError("ReadTimeout", "interrupted"),
    ]
    failed = await _answer(_Gateway(cut), [FIRST])

    assert isinstance(failed, CompletionFailed)
    assert failed.cost > 0
    total = failed.cost + failed.platform_cost
    assert [(item.key_id, item.cost) for item in failed.key_costs] == [(FIRST[1].id, total)]


def test_ozetin_gideri_olayda_anahtariyla_yazilir() -> None:
    key_id = uuid.uuid4()
    price = _model("gpt-6-luna").prices[0]
    done = ModelTry(uuid.uuid4(), uuid.uuid4(), None, price, None, "stop", DONE.usage)

    assert "key_costs" not in tried_payload(done, "summary")
    payload = tried_payload(replace(done, key_id=key_id), "summary")
    assert payload["key_costs"] == [{"key_id": str(key_id), "cost": payload["cost"]}]
