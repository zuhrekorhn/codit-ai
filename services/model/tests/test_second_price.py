"""İkinci fiyat kaynağı: OpenRouter'ın cevabı taklit edilir, uç gerçek uygulamayla denenir."""

import asyncio
import dataclasses
import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from model_service.adapters.openrouter_prices import MAX_BYTES, OpenRouterPrices
from model_service.domain.known_model import KnownKind, PriceSourceUnreachableError
from model_service.domain.managed_model import PriceAmounts

URL = "/v1/admin/known-models/second-price"
LONG = {
    "min_prompt_tokens": 272000,
    "prompt": "0.0000002",
    "completion": "0.00000075",
    "input_cache_read": "0.00000002",
    "input_cache_write": "0.00000025",
}
LUNA = {
    "prompt": "0.0000001",
    "completion": "0.0000005",
    "web_search": "0.01",
    "input_cache_read": "0.00000001",
    "input_cache_write": "0.000000125",
    "discount": 0,
    "overrides": [LONG],
}
LUNA_PRICE = PriceAmounts(
    input_per_mtok=10_000_000,
    output_per_mtok=50_000_000,
    cache_read_per_mtok=1_000_000,
    cache_write_per_mtok=12_500_000,
    unit=None,
    unit_price=None,
    long_above_tokens=272_000,
    long_input_per_mtok=20_000_000,
    long_output_per_mtok=75_000_000,
    long_cache_read_per_mtok=2_000_000,
    long_cache_write_per_mtok=25_000_000,
    web_search_per_call=1_000_000,
)


class FakeOpenRouter:
    def __init__(self) -> None:
        self.id = "openai/gpt-6-luna"
        self.rows: list[dict[str, Any]] = [
            {"tag": "openai/flex", "pricing": {"prompt": "0.00000005", "completion": "0.00000025"}},
            {"tag": "azure", "pricing": {"prompt": "9", "completion": "9"}},
            {"tag": "openai", "pricing": LUNA},
        ]
        self.answer: Callable[[], httpx2.Response] | None = None
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.answer is not None:
            return self.answer()
        body = {"data": {"id": self.id, "endpoints": self.rows}}
        return httpx2.Response(200, content=json.dumps(body).encode())


@pytest.fixture
def openrouter() -> FakeOpenRouter:
    return FakeOpenRouter()


@pytest.fixture
def provider_transport(openrouter: FakeOpenRouter) -> httpx2.MockTransport:
    return httpx2.MockTransport(openrouter)


def _read(
    openrouter: FakeOpenRouter, name: str = "openai/gpt-6-luna", kind: KnownKind = "text"
) -> PriceAmounts | None:
    async def read() -> PriceAmounts | None:
        source = OpenRouterPrices(httpx2.MockTransport(openrouter))
        try:
            return await source(name, kind)
        finally:
            await source.aclose()

    return asyncio.run(read())


def test_saglayicinin_kendi_satiri_okunur(openrouter: FakeOpenRouter) -> None:
    assert _read(openrouter) == LUNA_PRICE

    (request,) = openrouter.requests
    assert str(request.url) == "https://openrouter.ai/api/v1/models/openai/gpt-6-luna/endpoints"
    assert not {"authorization", "traceparent", "cookie"} & set(request.headers)


def test_claude_surumunun_noktasi_fark_sayilmaz(openrouter: FakeOpenRouter) -> None:
    openrouter.id = "anthropic/claude-opus-5.6"
    pricing = {"prompt": "0.000004", "completion": "0.00002", "web_search": "0.01"}
    openrouter.rows = [{"tag": "anthropic", "pricing": pricing}]

    price = _read(openrouter, "anthropic/claude-opus-5-6")

    # Aramayı yalnızca OpenAI'da açıyoruz, başkasının arama ücreti okunmaz.
    assert price == PriceAmounts(400_000_000, 2_000_000_000, None, None, None, None)


def test_googlein_onbellege_yazma_ucreti_okunmaz(openrouter: FakeOpenRouter) -> None:
    openrouter.id = "google/gemini-3.8-flash"
    pricing = {
        "prompt": "0.00000075",
        "completion": "0.00000375",
        "input_cache_write": "0.0000000416666666666667",
    }
    openrouter.rows = [{"tag": "google-ai-studio", "pricing": pricing}]

    price = _read(openrouter, "gemini/gemini-3.8-flash")

    assert price == PriceAmounts(75_000_000, 375_000_000, None, None, None, None)


def test_gorselde_cikis_gorselin_tokenidir(openrouter: FakeOpenRouter) -> None:
    openrouter.id = "openai/gpt-image-2.6-flare"
    pricing = {"prompt": "0.000008", "completion": "0.000008", "image_output": "0.00003"}
    openrouter.rows = [{"tag": "openai", "pricing": pricing}]

    price = _read(openrouter, "openai/gpt-image-2.6-flare", "image")

    assert price == PriceAmounts(800_000_000, 3_000_000_000, None, None, None, None)


@pytest.mark.parametrize(
    "changes",
    [
        {"prompt": None},
        {"prompt": "-1"},
        {"prompt": "yok"},
        {"prompt": "NaN"},
        # Tam sayı mikro-cent'e çevrilemeyen tutar yuvarlanmaz.
        {"input_cache_read": "0.00000000000000333"},
        {"request": "0.01"},
        {"overrides": [LONG, LONG]},
        {"overrides": [LONG | {"utc_start": "10:00"}]},
    ],
)
def test_cevrilemeyen_fiyat_bilinmiyor_sayilir(
    openrouter: FakeOpenRouter, changes: dict[str, Any]
) -> None:
    openrouter.rows = [{"tag": "openai", "pricing": LUNA | changes}]

    assert _read(openrouter) is None


def test_model_ya_da_kendi_satiri_yoksa_fiyat_bos_gelir(openrouter: FakeOpenRouter) -> None:
    openrouter.rows = [row for row in openrouter.rows if row["tag"] != "openai"]
    assert _read(openrouter) is None

    openrouter.answer = lambda: httpx2.Response(404)
    assert _read(openrouter) is None


def test_baska_modele_yonlendirilen_ad_kabul_edilmez(openrouter: FakeOpenRouter) -> None:
    openrouter.id = "openai/gpt-7-luna"

    assert _read(openrouter) is None


@pytest.mark.parametrize("name", ["fake-chat", "fake/x", "openai/", "openai/../x", "openai/a?b"])
def test_bilinmeyen_ad_icin_istek_gitmez(openrouter: FakeOpenRouter, name: str) -> None:
    assert _read(openrouter, name) is None
    assert openrouter.requests == []


def _down() -> httpx2.Response:
    raise httpx2.ConnectError("yok")


@pytest.mark.parametrize(
    "answer",
    [
        _down,
        lambda: httpx2.Response(500),
        lambda: httpx2.Response(302, headers={"location": "https://example.com"}),
        lambda: httpx2.Response(200, content=b" " * (MAX_BYTES + 1)),
    ],
)
def test_kaynak_cevap_vermezse_fiyat_yok_sanilmaz(
    openrouter: FakeOpenRouter, answer: Callable[[], httpx2.Response]
) -> None:
    openrouter.answer = answer

    with pytest.raises(PriceSourceUnreachableError):
        _read(openrouter)
    assert len(openrouter.requests) == 1


def test_uc_fiyati_doner(admin_client: TestClient, openrouter: FakeOpenRouter) -> None:
    params = {"gateway_model_name": "openai/gpt-6-luna", "kind": "text"}

    assert admin_client.get(URL, params=params).json() == {"price": dataclasses.asdict(LUNA_PRICE)}

    openrouter.answer = lambda: httpx2.Response(404)
    assert admin_client.get(URL, params=params).json() == {"price": None}

    openrouter.answer = _down
    response = admin_client.get(URL, params=params)
    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")


def test_uc_yalnizca_bildigi_saglayicilarin_adini_alir(
    admin_client: TestClient, openrouter: FakeOpenRouter
) -> None:
    for name in ("fake/x", "openai/../x", "openai/a/b", "gpt-6-luna"):
        params = {"gateway_model_name": name, "kind": "text"}
        assert admin_client.get(URL, params=params).status_code == 422
    assert openrouter.requests == []


def test_admin_olmayan_ulasamaz(admin_client: TestClient, sign_in: Any) -> None:
    sign_in(["user"])

    params = {"gateway_model_name": "openai/gpt-6-luna", "kind": "text"}
    assert admin_client.get(URL, params=params).status_code == 403
