"""Model seçimi ve tahmin senaryosu, bellek içi sahte bir katalog ile.

Tutarlar elle hesaplandı, birimi USD mikro-cent. "abcd" mesajı 512 giriş token'ı sayılır
(500 pay + 10 + 4 bayt / 2).
"""

import dataclasses
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import pytest

from model_service.application.estimate_completion import EstimateCompletion
from model_service.domain.history import ContextTooLongError
from model_service.domain.pricing import TokenPrice
from model_service.domain.selection import (
    CatalogModel,
    Estimate,
    ModelNotAvailableError,
    RoutingRule,
    RoutingUnavailableError,
)

pytestmark = pytest.mark.anyio
NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
TEXTS = ["abcd"]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _price(input_usd: int, output_usd: int, start: datetime = NOW) -> TokenPrice:
    return TokenPrice(input_usd * 100_000_000, output_usd * 100_000_000, None, None, start)


def _model(*prices: TokenPrice, window: int = 100_000, max_output: int = 1_000) -> CatalogModel:
    return CatalogModel(
        id=uuid.uuid4(),
        kind="text",
        status="active",
        gateway_model_name="m",
        context_window=window,
        max_output_tokens=max_output,
        reasoning_effort=None,
        prices=prices,
    )


CHEAP = _model(_price(1, 2))  # 512 x 100 + 1.000 x 200 = 251.200
EXPENSIVE = _model(_price(3, 15))  # 512 x 300 + 1.000 x 1.500 = 1.653.600
INACTIVE = dataclasses.replace(CHEAP, id=uuid.uuid4(), status="inactive")
IN_TEST = dataclasses.replace(CHEAP, id=uuid.uuid4(), status="test")
IMAGE = dataclasses.replace(
    CHEAP, id=uuid.uuid4(), kind="image", context_window=None, max_output_tokens=None, prices=()
)
UNPRICED = dataclasses.replace(CHEAP, id=uuid.uuid4(), prices=())


class InMemoryCatalog:
    def __init__(self, *models: CatalogModel, **rules: RoutingRule) -> None:
        self._models = {model.id: model for model in models}
        self._rules = rules

    async def model(self, model_id: uuid.UUID) -> CatalogModel | None:
        return self._models.get(model_id)

    async def rule(self, task_type: str) -> RoutingRule | None:
        return self._rules.get(task_type)


async def _auto(
    primary: CatalogModel, fallback: CatalogModel | None = None, texts: Sequence[str] = TEXTS
) -> Estimate:
    catalog = InMemoryCatalog(default=RoutingRule(primary, fallback))
    return await EstimateCompletion(catalog, clock=lambda: NOW)("auto", None, texts)


async def _manual(model: CatalogModel) -> Estimate:
    catalog = InMemoryCatalog(model, default=RoutingRule(EXPENSIVE, None))
    return await EstimateCompletion(catalog, clock=lambda: NOW)("manual", model.id, TEXTS)


async def test_otomatik_secim_default_kuralini_kullanir() -> None:
    result = await _auto(CHEAP, EXPENSIVE)

    selection = result.selection
    assert (selection.primary_model_id, selection.fallback_model_id) == (CHEAP.id, EXPENSIVE.id)
    assert (selection.selection_mode, selection.requested_model_id) == ("auto", None)
    # Görev türü henüz tahmin edilmiyor.
    assert (selection.task_type, selection.classifier_version) == (None, "none")


async def test_elle_secimde_yalnizca_o_model_vardir() -> None:
    result = await _manual(CHEAP)

    assert result.selection.primary_model_id == CHEAP.id
    assert result.selection.requested_model_id == CHEAP.id
    assert result.selection.fallback_model_id is None
    assert (result.estimated_cost, result.max_output_tokens) == (251_200, 1_000)


@pytest.mark.parametrize("model", [INACTIVE, IN_TEST, IMAGE], ids=["pasif", "test", "gorsel"])
async def test_aktif_metin_modeli_olmayan_elle_secilemez(model: CatalogModel) -> None:
    with pytest.raises(ModelNotAvailableError):
        await _manual(model)


async def test_katalogda_olmayan_model_elle_secilemez() -> None:
    with pytest.raises(ModelNotAvailableError):
        await EstimateCompletion(InMemoryCatalog(), clock=lambda: NOW)(
            "manual", uuid.uuid4(), TEXTS
        )


async def test_deneme_kendi_kuralini_kullanir() -> None:
    catalog = InMemoryCatalog(default=RoutingRule(EXPENSIVE, None), trial=RoutingRule(CHEAP, None))

    result = await EstimateCompletion(catalog, clock=lambda: NOW)("trial", None, TEXTS)

    assert result.selection.primary_model_id == CHEAP.id
    assert (result.selection.selection_mode, result.selection.task_type) == ("trial", None)


async def test_deneme_kurali_yoksa_default_kullanilir() -> None:
    catalog = InMemoryCatalog(default=RoutingRule(CHEAP, None))

    result = await EstimateCompletion(catalog, clock=lambda: NOW)("trial", None, TEXTS)

    assert result.selection.primary_model_id == CHEAP.id


async def test_hic_kural_yoksa_secim_yapilamaz() -> None:
    with pytest.raises(RoutingUnavailableError):
        await EstimateCompletion(InMemoryCatalog(), clock=lambda: NOW)("auto", None, TEXTS)


@pytest.mark.parametrize("model", [INACTIVE, IMAGE, UNPRICED], ids=["pasif", "gorsel", "fiyatsiz"])
async def test_kuraldaki_ana_model_kullanilamiyorsa_tutar_uretilmez(model: CatalogModel) -> None:
    with pytest.raises(RoutingUnavailableError):
        await _auto(model, CHEAP)


async def test_fiyati_olmayan_model_elle_secilirse_de_tutar_uretilmez() -> None:
    with pytest.raises(RoutingUnavailableError):
        await _manual(UNPRICED)


@pytest.mark.parametrize("model", [INACTIVE, IMAGE, UNPRICED], ids=["pasif", "gorsel", "fiyatsiz"])
async def test_kullanilamayan_yedek_secimden_cikar(model: CatalogModel) -> None:
    result = await _auto(CHEAP, model)

    assert result.selection.fallback_model_id is None
    assert result.estimated_cost == 251_200


@pytest.mark.parametrize(
    ("primary", "fallback"), [(CHEAP, EXPENSIVE), (EXPENSIVE, CHEAP)], ids=["yedek", "ana"]
)
async def test_tutar_iki_modelden_pahali_olana_gore_hesaplanir(
    primary: CatalogModel, fallback: CatalogModel
) -> None:
    assert (await _auto(primary, fallback)).estimated_cost == 1_653_600


async def test_cevap_surerken_baslayacak_zam_hesaba_girer() -> None:
    model = _model(_price(1, 2), _price(3, 15, NOW + timedelta(minutes=5)))

    assert (await _auto(model)).estimated_cost == 1_653_600


async def test_cevap_bittikten_sonra_baslayacak_zam_hesaba_girmez() -> None:
    model = _model(_price(1, 2), _price(3, 15, NOW + timedelta(minutes=6)))

    assert (await _auto(model)).estimated_cost == 251_200


async def test_gecmis_ile_en_uzun_cevap_pencereye_tam_sigabilir() -> None:
    assert (await _auto(_model(_price(1, 2), window=1_512))).estimated_cost == 251_200


async def test_uzun_gecmis_kirpilir_ve_tutar_kalan_mesajlarla_hesaplanir() -> None:
    texts = ["a" * 2_000, "b" * 2_000, "abcd"]

    # Yalnızca son soru kalır, tutar CHEAP'in tek mesajlık tutarıyla aynıdır.
    assert (await _auto(_model(_price(1, 2), window=1_512), texts=texts)).estimated_cost == 251_200


async def test_kirpilan_gecmise_gore_yedek_secimde_kalir() -> None:
    # Geçmişin tamamı yedeğe sığmazdı. Ana model için kırpılınca ona da sığıyor.
    texts = ["a" * 2_000, "b" * 2_000, "abcd"]
    fallback = _model(_price(1, 2), window=1_512)

    result = await _auto(_model(_price(1, 2), window=1_600), fallback, texts)

    assert result.selection.fallback_model_id == fallback.id


async def test_tek_basina_sigmayan_soru_reddedilir() -> None:
    with pytest.raises(ContextTooLongError):
        await _auto(_model(_price(1, 2), window=1_511), CHEAP)


async def test_gecmis_yalnizca_yedege_sigmiyorsa_yedek_cikar() -> None:
    result = await _auto(CHEAP, _model(_price(3, 15), window=1_511))

    assert result.selection.fallback_model_id is None
    assert result.estimated_cost == 251_200


async def test_daha_kisa_cevap_veren_yedek_kendi_siniriyla_hesaplanir() -> None:
    fallback = _model(_price(3, 15), max_output=100)

    result = await _auto(CHEAP, fallback)

    assert result.max_output_tokens == 1_000
    # Yedek: 512 x 300 + 100 x 1.500 = 303.600. Ana model 251.200 ile ondan ucuz.
    assert result.estimated_cost == 303_600
