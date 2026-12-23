"""Otomatik seçimde sorunun türüne göre model seçme, bellek içi sahte bir katalog ile.

"abcd" mesajı 512 giriş token'ı sayılır. En uzun cevap 1.000 token'dır.
"""

import dataclasses
import uuid
from collections.abc import Sequence
from typing import Any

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
    price,
    text_model,
)

from model_service.application.estimate_completion import EstimateCompletion
from model_service.domain.message import ChatMessage
from model_service.domain.selection import AnswerLimits, CatalogModel, RoutingRule, SelectionMode
from model_service.domain.task_type import TaskGuess

pytestmark = pytest.mark.anyio
MESSAGES = history("abcd")


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def _chosen(
    task_type: str | None,
    *,
    general: CatalogModel = CHEAP,
    mode: SelectionMode = "auto",
    messages: Sequence[ChatMessage] = MESSAGES,
    limits: AnswerLimits | None = None,
    rules: dict[str, CatalogModel] | None = None,
    **options: Any,
) -> uuid.UUID:
    """Genel model CHEAP, kodlama kuralının modeli EXPENSIVE iken seçilen model."""
    models = {"coding": EXPENSIVE} if rules is None else rules
    catalog = InMemoryCatalog(
        default=RoutingRule(general, None),
        **{name: RoutingRule(model, None) for name, model in models.items()},
    )
    estimate = EstimateCompletion(catalog, FixedPrompt(PROMPT), clock=lambda: NOW)
    result = await estimate(
        mode,
        None,
        messages,
        limits or AnswerLimits(),
        task=TaskGuess(task_type, "v"),
        **options,
    )
    # Kayda her zaman son sorunun türü geçer.
    assert result.selection.task_type == task_type
    return result.selection.primary_model_id


async def test_turun_kurali_varsa_onun_modeli_kullanilir() -> None:
    assert await _chosen("coding") == EXPENSIVE.id


@pytest.mark.parametrize("task_type", ["translation", None], ids=["kuralsiz", "bilinmeyen"])
async def test_turun_kurali_yoksa_genel_model_kullanilir(task_type: str | None) -> None:
    assert await _chosen(task_type) == CHEAP.id


@pytest.mark.parametrize("name", ["router", "trial"])
async def test_tur_olmayan_kural_adi_model_secemez(name: str) -> None:
    assert await _chosen(name, rules={name: EXPENSIVE}) == CHEAP.id


async def test_sohbette_kurali_olan_tur_gectiyse_model_degismez() -> None:
    earlier = [None, "translation", "coding"]

    assert await _chosen("simple_chat", earlier_task_types=earlier) == EXPENSIVE.id


async def test_sohbette_ilk_gelen_kural_gecerlidir() -> None:
    other = dataclasses.replace(EXPENSIVE, id=uuid.uuid4())
    rules = {"coding": EXPENSIVE, "math": other}

    assert await _chosen("math", rules=rules, earlier_task_types=["coding"]) == EXPENSIVE.id


@pytest.mark.parametrize("model", [INACTIVE, UNPRICED], ids=["pasif", "fiyatsiz"])
async def test_kuralin_modeli_kullanilamiyorsa_genel_model_cevaplar(model: CatalogModel) -> None:
    assert await _chosen("coding", rules={"coding": model}) == CHEAP.id


async def test_misafirde_tur_kurali_calismaz() -> None:
    assert await _chosen("coding", mode="trial") == CHEAP.id


async def test_gorsel_eklenen_mesajda_tur_kurali_calismaz() -> None:
    seeing = dataclasses.replace(CHEAP, id=uuid.uuid4(), provider="openai", has_vision=True)
    ruled = dataclasses.replace(EXPENSIVE, provider="openai", has_vision=True)
    question = dataclasses.replace(MESSAGES[0], images=(PHOTO,))

    chosen = await _chosen("coding", general=seeing, messages=[question], rules={"coding": ruled})

    assert chosen == seeing.id


async def test_istenirse_tur_kurallari_atlanir() -> None:
    assert await _chosen("coding", ignore_task_rules=True) == CHEAP.id


async def test_kredi_kuralin_modeline_yetmezse_genel_model_tam_cevap_verir() -> None:
    # CHEAP'in tam cevabı 251.200, EXPENSIVE'inki 1.653.600.
    assert await _chosen("coding", limits=AnswerLimits(max_cost=1_653_600)) == EXPENSIVE.id
    assert await _chosen("coding", limits=AnswerLimits(max_cost=1_653_599)) == CHEAP.id


async def test_gecmis_yalnizca_genel_modele_sigiyorsa_o_cevaplar() -> None:
    small = dataclasses.replace(EXPENSIVE, context_window=1_600)
    messages = history("a" * 2_000, "b" * 2_000, "abcd")

    assert await _chosen("coding", messages=messages, rules={"coding": small}) == CHEAP.id


async def test_gecmis_ikisine_de_sigmiyorsa_kuralin_modeli_kalir() -> None:
    small = dataclasses.replace(EXPENSIVE, context_window=1_600)
    general = dataclasses.replace(CHEAP, context_window=1_600)
    messages = history("a" * 2_000, "b" * 2_000, "abcd")

    chosen = await _chosen("coding", general=general, messages=messages, rules={"coding": small})

    assert chosen == small.id


async def test_kredi_genel_modele_yetmezse_kuralin_ucuz_modeli_kisa_cevap_verir() -> None:
    # Ucuzda 4.744 token eder. Pahalıda 948 token eder, en kısa cevap ise 1.000 token'dır.
    cheap, pricey = (text_model(price(1, usd), max_output=10_000) for usd in (2, 10))
    limits = AnswerLimits(max_cost=1_000_000)

    chosen = await _chosen("coding", general=pricey, rules={"coding": cheap}, limits=limits)

    assert chosen == cheap.id


async def test_ikisi_de_kisalacaksa_uzun_cevap_veren_secilir() -> None:
    # 10.000 token'lık cevap ikisine de sığmaz: ucuzda 4.744, pahalıda 1.897 token eder.
    cheap, pricey = (text_model(price(1, usd), max_output=10_000) for usd in (2, 5))
    limits = AnswerLimits(max_cost=1_000_000)

    for general, special in ((cheap, pricey), (pricey, cheap)):
        rules = {"coding": special}
        assert await _chosen("coding", general=general, rules=rules, limits=limits) == cheap.id
