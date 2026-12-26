"""GET /v1/admin/known-models: gerçek uygulama ve PostgreSQL ile, LiteLLM taklit."""

import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, update

from model_service.adapters.litellm_known_models import LiteLLMKnownModels
from model_service.adapters.tables import models
from model_service.domain.known_model import KnownModels
from model_service.seed import FAKE_MODEL_ID

pytestmark = pytest.mark.usefixtures("seeded")
URL = "/v1/admin/known-models"
SEARCH = {f"search_context_size_{size}": 0.01 for size in ("low", "medium", "high")}
LUNA = {
    "litellm_provider": "openai",
    "mode": "chat",
    "input_cost_per_token": 1e-07,
    "output_cost_per_token": 5e-07,
    "cache_read_input_token_cost": 1e-08,
    "cache_creation_input_token_cost": 1.25e-07,
    "input_cost_per_token_above_272k_tokens": 2e-07,
    "input_cost_per_token_above_272k_tokens_batches": 1e-07,
    "output_cost_per_token_above_272k_tokens": 7.5e-07,
    "input_cost_per_token_above_128k_tokens": None,
    "cache_read_input_token_cost_above_272k_tokens": 2e-08,
    "cache_creation_input_token_cost_above_272k_tokens": 2.5e-07,
    "search_context_cost_per_query": SEARCH,
    "supports_vision": True,
    "supports_function_calling": None,
    "supports_reasoning": True,
    "supports_none_reasoning_effort": True,
    "max_input_tokens": 922000,
    "max_output_tokens": 128000.0,
}


def _chat(provider: str, **changes: Any) -> dict[str, Any]:
    prices = {"input_cost_per_token": 1e-06, "output_cost_per_token": 2e-06}
    return {"litellm_provider": provider, "mode": "chat", **prices, **changes}


class FakeLiteLLM:
    def __init__(self) -> None:
        self.opened = ["gpt-6-luna", "fake-chat", "openai/gpt-6-luna"]
        self.prices: dict[str, Any] = {"gpt-6-luna": LUNA}
        self.status = 200
        self.source = "remote"

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        assert request.headers["Authorization"] == "Bearer yok"
        body = {
            "/v1/models": {"data": [{"id": name} for name in self.opened]},
            "/public/litellm_model_cost_map": self.prices,
            "/model/cost_map/source": {
                "source": self.source,
                "loaded_at": "2026-12-22T06:46:25+00:00",
            },
        }[request.url.path]
        return httpx2.Response(self.status, content=json.dumps(body).encode())


def _read(litellm: FakeLiteLLM) -> KnownModels:
    async def read() -> KnownModels:
        source = LiteLLMKnownModels(
            "http://litellm", "yok", transport=httpx2.MockTransport(litellm)
        )
        try:
            return await source.read()
        finally:
            await source.aclose()

    return asyncio.run(read())


@pytest.fixture
def litellm() -> FakeLiteLLM:
    return FakeLiteLLM()


@pytest.fixture
def litellm_transport(litellm: FakeLiteLLM) -> httpx2.AsyncBaseTransport:
    return httpx2.MockTransport(litellm)


@pytest.fixture
def items(admin_client: TestClient) -> Callable[[], dict[str, dict[str, Any]]]:
    def read() -> dict[str, dict[str, Any]]:
        response = admin_client.get(URL)
        assert response.status_code == 200, response.text
        return {item["gateway_model_name"]: item for item in response.json()["items"]}

    return read


def test_iki_adla_yazilan_model_tek_satirda_fiyatiyla_doner(admin_client: TestClient) -> None:
    assert admin_client.get(URL).json() == {
        "items": [
            {
                "provider": "openai",
                "gateway_model_name": "openai/gpt-6-luna",
                "kind": "text",
                "is_available": True,
                "is_supported": True,
                "capabilities": ["vision", "web_search"],
                "reasoning_efforts": ["none", "low", "medium"],
                "max_input_tokens": 922_000,
                "max_output_tokens": 128_000,
                "price": {
                    "input_per_mtok": 10_000_000,
                    "output_per_mtok": 50_000_000,
                    "cache_read_per_mtok": 1_000_000,
                    "cache_write_per_mtok": 12_500_000,
                    "unit": None,
                    "unit_price": None,
                    "long_above_tokens": 272_000,
                    "long_input_per_mtok": 20_000_000,
                    "long_output_per_mtok": 75_000_000,
                    "long_cache_read_per_mtok": 2_000_000,
                    "long_cache_write_per_mtok": 25_000_000,
                    "web_search_per_call": 1_000_000,
                },
                "price_changes_at": None,
                "has_off_peak_price": False,
                "closes_at": None,
                "successor": None,
                "catalog_model_id": None,
            }
        ],
        "prices_loaded_at": "2026-12-22T06:46:25Z",
    }


def test_saglayici_onekleri_ve_anahtarin_acmadigi_modeller(
    litellm: FakeLiteLLM, items: Callable[[], dict[str, dict[str, Any]]]
) -> None:
    litellm.prices = {
        "claude-opus-5-6": _chat("anthropic"),
        "gemini/gemini-4-helium": _chat("gemini"),
        "deepseek-chat": _chat("deepseek", input_cost_per_token=9e-06),
        "deepseek/deepseek-chat": _chat("deepseek", off_peak_pricing={"windows": []}),
        "azure/gpt-6-luna": _chat("azure"),
    }
    litellm.opened = ["openai/gpt-7", "openai/*"]
    found = items()

    assert {name: (item["provider"], item["is_available"]) for name, item in found.items()} == {
        "anthropic/claude-opus-5-6": ("anthropic", False),
        "gemini/gemini-4-helium": ("google", False),
        "deepseek/deepseek-chat": ("deepseek", False),
        "openai/gpt-7": ("openai", True),
    }
    # Fiyat listesinde henüz olmayan yeni model de görünür, bilinmeyenler boş gelir.
    new = found["openai/gpt-7"]
    assert (new["kind"], new["price"], new["is_supported"]) == (None, None, False)
    # İki satırdan önekli olan geçerlidir.
    deepseek = found["deepseek/deepseek-chat"]
    assert deepseek["price"]["input_per_mtok"] == 100_000_000
    assert deepseek["has_off_peak_price"] is True


def test_kapanan_model_tarihi_ve_yerine_onerilenle_doner(
    litellm: FakeLiteLLM, items: Callable[[], dict[str, dict[str, Any]]]
) -> None:
    litellm.opened = []
    litellm.prices = {
        "gpt-5.1-chat-latest": _chat(
            "openai", deprecation_date="2026-07-23", successor_model="gpt-5.6-sol"
        ),
        "gemini/gemini-3": _chat(
            "gemini", deprecation_date="2027-03-01", successor_model="gemini/gemini-4"
        ),
        "claude-opus-5-6": _chat("anthropic", deprecation_date="belli değil"),
    }

    assert {name: (item["closes_at"], item["successor"]) for name, item in items().items()} == {
        "openai/gpt-5.1-chat-latest": ("2026-07-23", "openai/gpt-5.6-sol"),
        "gemini/gemini-3": ("2027-03-01", "gemini/gemini-4"),
        "anthropic/claude-opus-5-6": (None, None),
    }


def test_ses_ve_gomme_modelleri_listede_yoktur(
    litellm: FakeLiteLLM, items: Callable[[], dict[str, dict[str, Any]]]
) -> None:
    litellm.prices = {
        "gpt-audio": _chat("openai", supported_output_modalities=["text", "audio"]),
        "text-embedding-3-small": _chat("openai", mode="embedding"),
        "gpt-5.2-pro": _chat("openai", mode="responses"),
    }
    litellm.opened = [f"openai/{name}" for name in litellm.prices]

    assert {name: item["is_supported"] for name, item in items().items()} == {
        "openai/gpt-5.2-pro": False
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"input_cost_per_token": None},
        # Mikro-centin altında kalan fiyat yuvarlanmaz.
        {"input_cost_per_token": 1.000000001e-06},
        # İki ayrı zam sınırı tek alana sığmaz.
        {
            "input_cost_per_token_above_128k_tokens": 2e-06,
            "output_cost_per_token_above_128k_tokens": 4e-06,
            "input_cost_per_token_above_256k_tokens": 3e-06,
            "output_cost_per_token_above_256k_tokens": 5e-06,
        },
        # Çıkışın zamlı fiyatı yok.
        {"input_cost_per_token_above_128k_tokens": 2e-06},
    ],
)
def test_eksik_ya_da_sigmayan_fiyat_sifir_degil_bos_gelir(
    litellm: FakeLiteLLM,
    items: Callable[[], dict[str, dict[str, Any]]],
    changes: dict[str, Any],
) -> None:
    litellm.prices = {"gpt-6-luna": _chat("openai", **changes)}

    assert items()["openai/gpt-6-luna"]["price"] is None


def test_arama_fiyati_boyuta_gore_degisiyorsa_yazilmaz(
    litellm: FakeLiteLLM, items: Callable[[], dict[str, dict[str, Any]]]
) -> None:
    uneven = SEARCH | {"search_context_size_high": 0.05}
    litellm.prices = {
        "gpt-6-luna": _chat("openai", search_context_cost_per_query=uneven),
        # Bu sağlayıcının araması bağlı değil.
        "claude-opus-5-6": _chat("anthropic", search_context_cost_per_query=SEARCH),
    }

    assert [item["price"]["web_search_per_call"] for item in items().values()] == [None, None]


def test_gorsel_modelinin_cikis_fiyati_gorsel_token_fiyatidir(
    litellm: FakeLiteLLM, items: Callable[[], dict[str, dict[str, Any]]]
) -> None:
    image = {
        "mode": "image_generation",
        "input_cost_per_token": 5e-06,
        "output_cost_per_token": 9e-06,
        "output_cost_per_image_token": 3e-05,
        "cache_read_input_token_cost": 1e-06,
    }
    litellm.prices = {
        "gpt-image-2.6-flare": {"litellm_provider": "openai", **image},
        "gemini/gemini-3-pro-image": {"litellm_provider": "gemini", **image},
        "1024-x-1024/dall-e-3": {"litellm_provider": "openai", **image},
    }
    litellm.opened = []
    found = items()

    assert {name: item["is_supported"] for name, item in found.items()} == {
        "gemini/gemini-3-pro-image": False,
        "openai/gpt-image-2.6-flare": True,
    }
    price = found["openai/gpt-image-2.6-flare"]["price"]
    assert (price["input_per_mtok"], price["output_per_mtok"], price["cache_read_per_mtok"]) == (
        500_000_000,
        3_000_000_000,
        None,
    )


def test_duyurulan_fiyat_degisikliginin_en_yakini_doner(
    litellm: FakeLiteLLM, items: Callable[[], dict[str, dict[str, Any]]]
) -> None:
    planned = [
        {"effective_at": "2999-06-01T00:00:00Z", "input_cost_per_token": 4e-06},
        {"effective_at": "2999-01-01T00:00:00Z", "input_cost_per_token": 3e-06},
        # Bizde karşılığı olmayan bir ücret, uyarı vermez.
        {"effective_at": "2998-01-01T00:00:00Z", "input_cost_per_token_ultrafast": 9e-06},
        # Okunamayan günler listeyi düşürmez.
        {"effective_at": "yakında", "input_cost_per_token": 5e-06},
        {"effective_at": "2998-01-01", "input_cost_per_token": 5e-06},
    ]
    litellm.prices = {"gemini/gemini-3.8-flash": _chat("gemini", scheduled_pricing=planned)}
    found = items()["gemini/gemini-3.8-flash"]

    assert found["price_changes_at"] == "2999-01-01T00:00:00Z"
    assert found["price"]["input_per_mtok"] == 100_000_000


def test_gunu_gelen_fiyat_uygulanir(
    litellm: FakeLiteLLM, items: Callable[[], dict[str, dict[str, Any]]]
) -> None:
    planned = [
        {"effective_at": "2021-01-01T00:00:00Z", "input_cost_per_token": 3e-06},
        {"effective_at": "2020-01-01T00:00:00Z", "input_cost_per_token": 2e-06},
        {"effective_at": "2020-01-01T00:00:00", "cache_read_input_token_cost": None},
    ]
    litellm.prices = {
        "gemini/gemini-3.8-flash": _chat(
            "gemini", cache_read_input_token_cost=1e-07, scheduled_pricing=planned
        )
    }
    found = items()["gemini/gemini-3.8-flash"]

    assert found["price_changes_at"] is None
    assert found["price"]["input_per_mtok"] == 300_000_000
    assert found["price"]["cache_read_per_mtok"] is None


@pytest.mark.parametrize(
    ("changes", "is_complete"),
    [
        ({}, True),
        ({"cache_read_input_token_cost": None}, True),
        ({"cache_read_input_token_cost": 1.000000001e-07}, False),
        ({"cache_creation_input_token_cost_above_272k_tokens": 1.000000001e-07}, False),
        ({"search_context_cost_per_query": SEARCH | {"search_context_size_high": 0.05}}, False),
        ({"input_cost_per_token": None}, False),
    ],
)
def test_okunamayan_tutar_ucreti_yok_sayilmaz(
    litellm: FakeLiteLLM, changes: dict[str, Any], is_complete: bool
) -> None:
    litellm.prices = {"gpt-6-luna": {**LUNA, **changes}}
    found = _read(litellm)

    assert [model.is_price_complete for model in found.models] == [is_complete]
    assert found.is_remote is True


def test_litellm_eski_kopyaya_donduyse_liste_internetten_sayilmaz(
    litellm: FakeLiteLLM,
) -> None:
    litellm.source = "local"

    assert _read(litellm).is_remote is False


@pytest.mark.parametrize("name", ["gpt-6-luna", "openai/gpt-6-luna"])
def test_katalogdaki_model_onekli_ya_da_oneksiz_adiyla_taninir(
    engine: Engine, items: Callable[[], dict[str, dict[str, Any]]], name: str
) -> None:
    with engine.begin() as connection:
        connection.execute(
            update(models)
            .where(models.c.id == FAKE_MODEL_ID)
            .values(provider="openai", gateway_model_name=name)
        )

    assert items()["openai/gpt-6-luna"]["catalog_model_id"] == str(FAKE_MODEL_ID)


def test_litellm_listeyi_vermezse_503_doner(admin_client: TestClient, litellm: FakeLiteLLM) -> None:
    litellm.status = 401

    response = admin_client.get(URL)

    assert (response.status_code, response.json()["code"]) == (503, "service_unavailable")


def test_yonetici_olmayan_goremez(
    admin_client: TestClient, sign_in: Callable[[list[str]], None]
) -> None:
    sign_in(["user"])

    assert admin_client.get(URL).status_code == 403


THINKS = {"supports_reasoning": True}
ADAPTIVE = THINKS | {"supports_adaptive_thinking": True}


@pytest.mark.parametrize(
    ("provider", "entry", "efforts"),
    [
        ("openai", {}, []),
        ("openai", THINKS, ["low", "medium"]),
        ("openai", THINKS | {"supports_none_reasoning_effort": False}, ["low", "medium"]),
        ("openai", THINKS | {"supports_low_reasoning_effort": False}, ["medium"]),
        ("openai", THINKS | {"reasoning_effort_levels": ["high"]}, []),
        ("openai", THINKS | {"reasoning_effort_levels": ["medium"]}, ["medium"]),
        ("anthropic", ADAPTIVE, ["none", "low", "medium"]),
        ("anthropic", ADAPTIVE | {"thinking_always_on": True}, ["low", "medium"]),
        # Claude 4.5: düşünmeye ayırdığı pay kısa cevabın sınırına sığmıyor.
        ("anthropic", THINKS, ["none"]),
        ("gemini", THINKS, ["low", "medium"]),
        ("deepseek", THINKS, ["none", "low"]),
        ("openai", {"mode": "image_generation"}, []),
    ],
)
def test_modelin_kabul_ettigi_dusunme_ayarlari_doner(
    litellm: FakeLiteLLM, provider: str, entry: dict[str, Any], efforts: list[str]
) -> None:
    litellm.opened = []
    litellm.prices = {"yeni": _chat(provider, **entry)}

    (model,) = _read(litellm).models

    assert list(model.reasoning_efforts) == efforts


def test_gemini_2_5_flash_dusunmeyi_kapatabilir(litellm: FakeLiteLLM) -> None:
    litellm.opened = []
    litellm.prices = {"gemini/gemini-2.5-flash-lite": _chat("gemini", **THINKS)}

    (model,) = _read(litellm).models

    assert model.reasoning_efforts == ("none", "low", "medium")


def test_fiyat_listesinde_olmayan_modelde_butun_dusunme_ayarlari_doner(
    litellm: FakeLiteLLM,
) -> None:
    litellm.opened = ["openai/yeni"]
    litellm.prices = {}

    (model,) = _read(litellm).models

    assert model.reasoning_efforts == ("none", "low", "medium")


def test_diger_anahtar_yuvalarinin_modelleri_ayri_saglayici_gibi_gorunmez(
    litellm: FakeLiteLLM,
) -> None:
    # Yuvanın adı modelin adına önek olur (ADR 0010). Panel modeli bir kez gösterir.
    litellm.opened = ["openai/gpt-7", "openai-2/gpt-7", "openai-3/*", "gemini-2/gemini-9"]
    litellm.prices = {}

    models = _read(litellm).models

    names = [model.gateway_model_name for model in models]
    assert sorted(names) == ["gemini/gemini-9", "openai/gpt-7"]
