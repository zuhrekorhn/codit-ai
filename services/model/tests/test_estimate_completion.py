"""Model seçimi ve tahmin senaryosu, bellek içi sahte bir katalog ile.

Tutarlar elle hesaplandı, birimi USD mikro-cent. "abcd" mesajı 512 giriş token'ı sayılır
(500 pay + 10 + 4 bayt / 2).
"""

import dataclasses
import uuid
from collections.abc import Sequence
from datetime import timedelta

import pytest
from chat_history import IMAGE as PHOTO
from chat_history import history
from fake_catalog import (
    CHEAP,
    EXPENSIVE,
    INACTIVE,
    NOW,
    PROMPT,
    UNPRICED,
    FixedPrompt,
    InMemoryCatalog,
)
from fake_catalog import price as _price
from fake_catalog import text_model as _model

from model_service.application.estimate_completion import EstimateCompletion
from model_service.domain.history import ContextTooLongError
from model_service.domain.message import ChatMessage
from model_service.domain.pricing import LongInputPrice
from model_service.domain.selection import (
    AnswerLimits,
    CatalogModel,
    CostLimitTooLowError,
    Estimate,
    ModelCannotSeeImagesError,
    ModelNotAvailableError,
    RoutingRule,
    RoutingUnavailableError,
    SelectionMode,
)
from model_service.domain.system_prompt import SystemPrompt

pytestmark = pytest.mark.anyio
MESSAGES = history("abcd")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


IN_TEST = dataclasses.replace(CHEAP, id=uuid.uuid4(), status="test")
IMAGE = dataclasses.replace(
    CHEAP, id=uuid.uuid4(), kind="image", context_window=None, max_output_tokens=None, prices=()
)


async def _auto(
    primary: CatalogModel,
    fallback: CatalogModel | None = None,
    messages: Sequence[ChatMessage] = MESSAGES,
) -> Estimate:
    catalog = InMemoryCatalog(default=RoutingRule(primary, fallback))
    return await EstimateCompletion(catalog, FixedPrompt(PROMPT), clock=lambda: NOW)(
        "auto", None, messages
    )


async def _limited(
    primary: CatalogModel, fallback: CatalogModel | None = None, **limits: int
) -> Estimate:
    catalog = InMemoryCatalog(default=RoutingRule(primary, fallback))
    estimate = EstimateCompletion(catalog, FixedPrompt(PROMPT), clock=lambda: NOW)
    return await estimate("auto", None, MESSAGES, AnswerLimits(**limits))


async def _manual(model: CatalogModel) -> Estimate:
    catalog = InMemoryCatalog(model, default=RoutingRule(EXPENSIVE, None))
    return await EstimateCompletion(catalog, FixedPrompt(PROMPT), clock=lambda: NOW)(
        "manual", model.id, MESSAGES
    )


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
        await EstimateCompletion(InMemoryCatalog(), FixedPrompt(PROMPT), clock=lambda: NOW)(
            "manual", uuid.uuid4(), MESSAGES
        )


async def test_deneme_kendi_kuralini_kullanir() -> None:
    catalog = InMemoryCatalog(default=RoutingRule(EXPENSIVE, None), trial=RoutingRule(CHEAP, None))

    result = await EstimateCompletion(catalog, FixedPrompt(PROMPT), clock=lambda: NOW)(
        "trial", None, MESSAGES
    )

    assert result.selection.primary_model_id == CHEAP.id
    assert (result.selection.selection_mode, result.selection.task_type) == ("trial", None)


async def test_deneme_kurali_yoksa_default_kullanilir() -> None:
    catalog = InMemoryCatalog(default=RoutingRule(CHEAP, None))

    result = await EstimateCompletion(catalog, FixedPrompt(PROMPT), clock=lambda: NOW)(
        "trial", None, MESSAGES
    )

    assert result.selection.primary_model_id == CHEAP.id


async def test_hic_kural_yoksa_secim_yapilamaz() -> None:
    with pytest.raises(RoutingUnavailableError):
        await EstimateCompletion(InMemoryCatalog(), FixedPrompt(PROMPT), clock=lambda: NOW)(
            "auto", None, MESSAGES
        )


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
    messages = history("a" * 2_000, "b" * 2_000, "abcd")

    # Yalnızca son soru kalır, tutar CHEAP'in tek mesajlık tutarıyla aynıdır.
    assert (
        await _auto(_model(_price(1, 2), window=1_512), messages=messages)
    ).estimated_cost == 251_200


async def test_kirpilan_gecmise_gore_yedek_secimde_kalir() -> None:
    # Geçmişin tamamı yedeğe sığmazdı. Ana model için kırpılınca ona da sığıyor.
    messages = history("a" * 2_000, "b" * 2_000, "abcd")
    fallback = _model(_price(1, 2), window=1_512)

    result = await _auto(_model(_price(1, 2), window=1_600), fallback, messages)

    assert result.selection.fallback_model_id == fallback.id


async def test_ozetin_tokenlari_tutara_girer() -> None:
    catalog = InMemoryCatalog(default=RoutingRule(CHEAP, None))
    estimate = EstimateCompletion(catalog, FixedPrompt(PROMPT), clock=lambda: NOW)

    plain = await estimate("auto", None, MESSAGES)
    short = await estimate("auto", None, MESSAGES, summary="a" * 2_000)
    long = await estimate("auto", None, MESSAGES, summary="a" * 4_000)

    assert plain.estimated_cost == 251_200
    # 2.000 bayt daha 1.000 token eder, 1.000 x 100.
    assert long.estimated_cost - short.estimated_cost == 100_000


async def test_tek_basina_sigmayan_soru_reddedilir() -> None:
    with pytest.raises(ContextTooLongError):
        await _auto(_model(_price(1, 2), window=1_511), CHEAP)


async def test_gecmis_yalnizca_yedege_sigmiyorsa_yedek_cikar() -> None:
    result = await _auto(CHEAP, _model(_price(3, 15), window=1_511))

    assert result.selection.fallback_model_id is None
    assert result.estimated_cost == 251_200


async def test_gecmis_yedege_sigmiyorsa_yedek_icin_ayrica_kirpilir() -> None:
    # Ana modele geçmişin tamamı sığar: 2.532 token. Yedeğe yalnızca son soru sığar.
    messages = history("a" * 2_000, "b" * 2_000, "abcd")
    fallback = _model(_price(3, 15), window=1_512)

    result = await _auto(CHEAP, fallback, messages)

    assert result.selection.fallback_model_id == fallback.id
    # Yedek 1.653.600 tutar. Ana model kendi uzun geçmişiyle 2.532 x 100 + 1.000 x 200 eder.
    assert result.estimated_cost == 1_653_600
    # Kullanıcıya cevap verecek olan ana model geçmişin tamamını görüyor.
    assert not result.is_reduced


async def test_uzun_gecmisi_goren_ucuz_ana_model_rezervi_belirleyebilir() -> None:
    messages = history("a" * 40_000, "b" * 40_000, "abcd")
    fallback = _model(_price(3, 15), window=1_512)

    # 40.532 x 100 + 1.000 x 200. Yedeğin kısa geçmişi 1.653.600 tutar.
    assert (await _auto(CHEAP, fallback, messages)).estimated_cost == 4_253_200


async def test_kisa_cevapli_yedekte_gecmise_daha_cok_yer_kalir() -> None:
    # Yedeğe 1.632 token'lık geçmiş ve 100 token'lık cevap tam sığar.
    messages = history("a" * 1_100, "b" * 1_100, "abcd")
    fits, tight = (_model(_price(30, 150), window=w, max_output=100) for w in (1_732, 1_731))

    whole = await _auto(CHEAP, fits, messages)
    trimmed = await _auto(CHEAP, tight, messages)

    assert whole.estimated_cost == 1_632 * 3_000 + 100 * 15_000
    assert trimmed.estimated_cost == 512 * 3_000 + 100 * 15_000


async def test_aramada_yedegin_yerinden_de_arama_payi_dusulur() -> None:
    # Soru 512, cevap 1.000 ve arama payı 16.500 token. Yedek arayamasa da pay düşülür.
    fits, tight = (_model(_price(3, 15), window=window) for window in (18_012, 18_011))

    assert (await _searching(fallback=fits)).selection.fallback_model_id == fits.id
    result = await _searching(fallback=tight)
    assert (result.selection.fallback_model_id, result.selection.web_search) == (None, True)


async def test_daha_kisa_cevap_veren_yedek_kendi_siniriyla_hesaplanir() -> None:
    fallback = _model(_price(3, 15), max_output=100)

    result = await _auto(CHEAP, fallback)

    assert result.max_output_tokens == 1_000
    # Yedek: 512 x 300 + 100 x 1.500 = 303.600. Ana model 251.200 ile ondan ucuz.
    assert result.estimated_cost == 303_600


async def test_istenen_kisa_cevabin_maliyeti_hesaplanir() -> None:
    result = await _limited(CHEAP, max_output_tokens=600)

    # 512 x 100 + 600 x 200
    assert (result.max_output_tokens, result.estimated_cost) == (600, 171_200)


async def test_istenen_uzunluk_modelin_sinirini_asamaz() -> None:
    assert (await _limited(CHEAP, max_output_tokens=5_000)).max_output_tokens == 1_000


async def test_cevap_tutara_sigacak_kadar_kisalir() -> None:
    long = _model(_price(1, 2), max_output=16_000)

    result = await _limited(long, max_cost=451_399)

    # 451.399 - 51.200 = 400.199, 200'den 2.000 token eder.
    assert (result.max_output_tokens, result.estimated_cost) == (2_000, 451_200)


async def test_tutar_yeterliyse_cevap_kisalmaz() -> None:
    assert (await _limited(CHEAP, max_cost=10_000_000)).max_output_tokens == 1_000


async def test_en_kisa_cevaba_yetmeyen_tutar_reddedilir() -> None:
    long = _model(_price(1, 2), max_output=16_000)

    assert (await _limited(long, max_cost=251_200)).max_output_tokens == 1_000
    with pytest.raises(CostLimitTooLowError):
        await _limited(long, max_cost=251_199)
    # Çağıran zaten daha kısa bir cevap istediyse o kadarı yeter.
    assert (await _limited(long, max_cost=171_200, max_output_tokens=600)).max_output_tokens == 600


async def test_tutara_sigmayan_yedek_kullaniciyi_reddettirmez() -> None:
    result = await _limited(CHEAP, EXPENSIVE, max_cost=251_200)

    assert result.selection.fallback_model_id is None
    assert (result.max_output_tokens, result.estimated_cost) == (1_000, 251_200)


async def test_tutar_yedekte_daha_kisa_cevaba_yetiyorsa_sinir_odur() -> None:
    primary = _model(_price(1, 2), max_output=16_000)
    fallback = _model(_price(3, 15), max_output=16_000)

    result = await _limited(primary, fallback, max_cost=3_153_600)

    # Yedekte 512 x 300 = 153.600, kalan 3.000.000 1.500'den 2.000 token eder.
    assert result.selection.fallback_model_id == fallback.id
    assert (result.max_output_tokens, result.estimated_cost) == (2_000, 3_153_600)


async def test_kisa_cevapli_yedek_ana_modeli_kisaltmaz() -> None:
    primary = _model(_price(1, 2), max_output=4_000)

    result = await _limited(primary, EXPENSIVE, max_cost=1_653_600)

    assert result.selection.fallback_model_id == EXPENSIVE.id
    assert (result.max_output_tokens, result.estimated_cost) == (4_000, 1_653_600)


async def test_kisa_cevap_istemek_kirpilan_gecmisi_degistirmez() -> None:
    # Pencere, en uzun cevapla birlikte yalnızca son soruya yeter.
    model = _model(_price(1, 2), window=1_512)
    messages = history("a" * 200, "b" * 200, "abcd")
    catalog = InMemoryCatalog(default=RoutingRule(model, None))
    estimate = EstimateCompletion(catalog, FixedPrompt(PROMPT), clock=lambda: NOW)

    result = await estimate("auto", None, messages, AnswerLimits(max_output_tokens=600))

    assert result.estimated_cost == 171_200


# Aramalı model: bir arama 1.000.000. Rezervde iki arama ve 16.500 token ek giriş vardır.
SEARCHING = dataclasses.replace(
    CHEAP,
    id=uuid.uuid4(),
    prices=(dataclasses.replace(_price(1, 2), web_search_per_call=1_000_000),),
    can_search=True,
)


async def _searching(
    primary: CatalogModel = SEARCHING,
    fallback: CatalogModel | None = None,
    prompt: SystemPrompt | None = PROMPT,
    mode: SelectionMode = "auto",
    messages: Sequence[ChatMessage] = MESSAGES,
    max_cost: int | None = None,
) -> Estimate:
    catalog = InMemoryCatalog(default=RoutingRule(primary, fallback))
    estimate = EstimateCompletion(catalog, FixedPrompt(prompt), clock=lambda: NOW)
    return await estimate(mode, None, messages, AnswerLimits(max_cost=max_cost), web_search=True)


@pytest.mark.parametrize("mode", ["auto", "trial"])
async def test_aramali_rezerv_iki_aramayi_ve_getirecekleri_metni_kapsar(
    mode: SelectionMode,
) -> None:
    result = await _searching(mode=mode)

    assert (result.selection.web_search, result.web_search_off) == (True, None)
    # (512 + 16.500) x 100 + 1.000 x 200 + 2 x 1.000.000.
    assert result.estimated_cost == 3_901_200


async def test_arama_istenmezse_rezerv_degismez() -> None:
    result = await _auto(SEARCHING)

    assert (result.selection.web_search, result.web_search_off) == (False, None)
    assert result.estimated_cost == 251_200


@pytest.mark.parametrize(
    ("model", "prompt", "reason"),
    [
        (CHEAP, PROMPT, "model"),
        (dataclasses.replace(CHEAP, can_search=True), PROMPT, "model"),
        (SEARCHING, SystemPrompt("v1", "Kısa yaz."), "unavailable"),
        (SEARCHING, None, "unavailable"),
    ],
    ids=["yetenek_yok", "fiyat_yok", "arama_bolumu_yok", "prompt_yok"],
)
async def test_aranamayan_cevap_aramasiz_hesaplanir(
    model: CatalogModel, prompt: SystemPrompt | None, reason: str
) -> None:
    result = await _searching(model, prompt=prompt)

    assert (result.selection.web_search, result.web_search_off) == (False, reason)
    assert result.estimated_cost == 251_200


async def test_arama_ucreti_unutulmus_zam_yaklasirken_aranmaz() -> None:
    soon = _price(1, 2, NOW + timedelta(minutes=1))

    result = await _searching(dataclasses.replace(SEARCHING, prices=(*SEARCHING.prices, soon)))

    assert result.web_search_off == "model"


async def test_kredi_aramaya_yetmezse_cevap_aramasiz_verilir() -> None:
    enough = await _searching(max_cost=3_901_200)
    short = await _searching(max_cost=3_901_199)

    assert enough.selection.web_search
    assert (short.selection.web_search, short.web_search_off) == (False, "credit")
    assert (short.estimated_cost, short.max_output_tokens) == (251_200, 1_000)


async def test_kredi_aramasiz_cevaba_da_yetmezse_istek_reddedilir() -> None:
    with pytest.raises(CostLimitTooLowError):
        await _searching(max_cost=100)


async def test_aramaya_yer_yoksa_cevap_aramasiz_verilir() -> None:
    # Soru 512 ve cevap 1.000 token, ikisi 10.000'e sığar. Aramanın 16.500 token'ı sığmaz.
    result = await _searching(dataclasses.replace(SEARCHING, context_window=10_000))

    assert (result.selection.web_search, result.web_search_off) == (False, "unavailable")


async def test_aramayi_bilmeyen_yedek_secimde_kalir_ve_aramasiz_hesaplanir() -> None:
    result = await _searching(fallback=EXPENSIVE)

    assert result.selection.web_search
    assert result.selection.fallback_model_id == EXPENSIVE.id
    # Yedeğin aramasız tutarı 1.653.600, aramalı ana model ondan pahalıdır.
    assert result.estimated_cost == 3_901_200


async def test_aramanin_metni_uzun_giris_sinirina_girer() -> None:
    long = LongInputPrice(10_000, 200_000_000, 400_000_000, None, None)
    price = dataclasses.replace(SEARCHING.prices[0], long_input=long)

    result = await _searching(dataclasses.replace(SEARCHING, prices=(price,)))

    # 17.012 x 200 + 1.000 x 400 + 2 x 1.000.000.
    assert result.estimated_cost == 5_802_400


def _seeing(model: CatalogModel, provider: str = "openai") -> CatalogModel:
    return dataclasses.replace(model, id=uuid.uuid4(), provider=provider, has_vision=True)


WITH_PHOTO = [dataclasses.replace(MESSAGES[0], images=(PHOTO,))]


async def test_gorselli_soruda_gorselin_tokenlari_tutara_girer() -> None:
    result = await _auto(_seeing(CHEAP), messages=WITH_PHOTO)

    # 3.000 token daha, token'ı 100 mikro-cent.
    assert result.estimated_cost == 251_200 + 300_000


async def test_gorseli_okuyamayan_yedek_secimden_cikar() -> None:
    result = await _auto(_seeing(CHEAP), EXPENSIVE, WITH_PHOTO)

    assert result.selection.fallback_model_id is None


async def test_birinci_tercih_gorseli_okuyamiyorsa_yedek_yerine_gecer() -> None:
    fallback = _seeing(EXPENSIVE)

    result = await _auto(CHEAP, fallback, WITH_PHOTO)

    assert result.selection.primary_model_id == fallback.id
    assert result.selection.fallback_model_id is None


@pytest.mark.parametrize(
    "model", [CHEAP, _seeing(CHEAP, "anthropic")], ids=["yetenek yok", "firma ölçülmedi"]
)
async def test_gorseli_okuyabilen_model_yoksa_istek_reddedilir(model: CatalogModel) -> None:
    with pytest.raises(ModelCannotSeeImagesError):
        await _auto(model, messages=WITH_PHOTO)


async def test_eski_mesajdaki_gorsel_modeli_degistirmez_ama_sayilir() -> None:
    _, answer, question = history("abcd", "abcd", "abcd")

    result = await _auto(CHEAP, messages=[*WITH_PHOTO, answer, question])

    assert result.selection.primary_model_id == CHEAP.id
    # İki mesaj daha (24 token) ve görsel, token'ı 100 mikro-cent.
    assert result.estimated_cost == 251_200 + 302_400
