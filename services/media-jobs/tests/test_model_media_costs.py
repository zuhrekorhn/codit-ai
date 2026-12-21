"""model'in görsel tahmin ucunu çağıran istemci. model sahtedir."""

import json
import logging
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Any

import httpx2
import pytest
from codit_platform.http_client import ServiceClient

from media_jobs_service.adapters.model_media_costs import ModelMediaCosts
from media_jobs_service.domain.job import PriceCopy
from media_jobs_service.ports.media_costs import MediaCost, ModelNotAvailableError
from media_jobs_service.ports.unavailable import UnavailableError

pytestmark = pytest.mark.anyio
MODEL = uuid.uuid4()
OPTIONS = {"aspect": "square", "quality": "low"}
TOKEN_COST: dict[str, Any] = {
    "model_id": str(MODEL),
    "gateway_model_name": "gorsel-model",
    "kind": "image",
    "options": OPTIONS,
    "size": "1024x1024",
    "width": 1024,
    "height": 1024,
    "pricing": "token",
    "input_per_mtok": 500_000_000,
    "output_per_mtok": 3_000_000_000,
    "unit": None,
    "unit_price": None,
    "expected_output_tokens": 1056,
    "measured": True,
    "estimated_input_tokens": 90,
    "typical_input_tokens": 90,
    "estimated_cost": 3_213_000,
    "typical_cost": 3_213_000,
}
UNIT_COST = TOKEN_COST | {
    "pricing": "unit",
    "input_per_mtok": None,
    "output_per_mtok": None,
    "unit": "image",
    "unit_price": 4_000_000,
    "expected_output_tokens": None,
    "measured": False,
    "estimated_input_tokens": None,
    "typical_input_tokens": None,
    "estimated_cost": 4_000_000,
    "typical_cost": 4_000_000,
}

Answer = Callable[[httpx2.Request], httpx2.Response]


class Model:
    def __init__(self) -> None:
        self.answer: Answer = lambda _: httpx2.Response(200, json=TOKEN_COST)
        self.bodies: list[dict[str, Any]] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/internal/media/estimate"
        self.bodies.append(json.loads(request.content))
        return self.answer(request)


@pytest.fixture
def model() -> Model:
    return Model()


@pytest.fixture
async def costs(model: Model) -> AsyncIterator[ModelMediaCosts]:
    transport = httpx2.MockTransport(model)
    async with ServiceClient(
        "model", "http://model", transport=transport, retry_base_delay=0
    ) as client:
        yield ModelMediaCosts(client)


async def test_token_fiyatinin_kopyasi_doner(costs: ModelMediaCosts, model: Model) -> None:
    cost = await costs.estimate(MODEL, OPTIONS, 40)

    assert cost == MediaCost(
        model_id=MODEL,
        gateway_model_name="gorsel-model",
        size="1024x1024",
        width=1024,
        height=1024,
        price=PriceCopy(
            "token", 500_000_000, 3_000_000_000, None, None, 1056, 90, 3_213_000, 3_213_000
        ),
    )
    assert model.bodies == [
        {"kind": "image", "model_id": str(MODEL), "options": OPTIONS, "prompt_bytes": 40}
    ]


async def test_model_ve_metin_yoksa_alanlari_bos_gider(
    costs: ModelMediaCosts, model: Model
) -> None:
    await costs.estimate(None, OPTIONS, None)

    assert model.bodies == [{"kind": "image", "model_id": None, "options": OPTIONS}]


async def test_birim_fiyatinin_kopyasi_doner(costs: ModelMediaCosts, model: Model) -> None:
    model.answer = lambda _: httpx2.Response(200, json=UNIT_COST)

    cost = await costs.estimate(MODEL, OPTIONS, 40)

    assert cost.price == PriceCopy(
        "unit", None, None, "image", 4_000_000, None, None, 4_000_000, 4_000_000
    )


async def test_kullanilamayan_model_ayri_hata_verir(costs: ModelMediaCosts, model: Model) -> None:
    model.answer = lambda _: httpx2.Response(422, json={"code": "model_not_available"})

    with pytest.raises(ModelNotAvailableError):
        await costs.estimate(MODEL, OPTIONS, 40)


@pytest.mark.parametrize(
    "answer",
    [
        httpx2.Response(422, json={"code": "validation_failed"}),
        httpx2.Response(403, json={"code": "forbidden"}),
        httpx2.Response(401, json={"code": "unauthenticated"}),
        httpx2.Response(404, text="<html>"),
        httpx2.Response(500, json={"code": "internal_error"}),
    ],
    ids=["alanlar", "yetki", "token", "okunamayan", "kod hatası"],
)
async def test_diger_retler_hata_loguyla_cevapsiz_sayilir(
    costs: ModelMediaCosts, model: Model, answer: httpx2.Response, caplog: pytest.LogCaptureFixture
) -> None:
    model.answer = lambda _: answer

    with caplog.at_level(logging.ERROR), pytest.raises(UnavailableError):
        await costs.estimate(MODEL, OPTIONS, 40)

    assert [r.getMessage() for r in caplog.records] == ["model.media_estimate_refused"]


async def test_cevap_vermeyen_model_tekrar_denenmez(costs: ModelMediaCosts, model: Model) -> None:
    model.answer = lambda _: httpx2.Response(503, json={"code": "service_unavailable"})

    with pytest.raises(UnavailableError):
        await costs.estimate(MODEL, OPTIONS, 40)

    assert len(model.bodies) == 1


async def test_baglanti_hatasi_cevapsiz_sayilir(costs: ModelMediaCosts, model: Model) -> None:
    def refuse(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("yok", request=request)

    model.answer = refuse

    with pytest.raises(UnavailableError):
        await costs.estimate(MODEL, OPTIONS, 40)

    assert len(model.bodies) == 1


@pytest.mark.parametrize(
    "body",
    [
        TOKEN_COST | {"unit_price": 4_000_000},
        TOKEN_COST | {"typical_input_tokens": None},
        UNIT_COST | {"input_per_mtok": 1},
        TOKEN_COST | {"pricing": "video_second"},
        {"model_id": "kimlik değil"},
    ],
    ids=["tokende birim fiyatı", "tipik giriş yok", "birimde token fiyatı", "tür", "bozuk"],
)
async def test_okunamayan_fiyat_kabul_edilmez(
    costs: ModelMediaCosts, model: Model, body: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    model.answer = lambda _: httpx2.Response(200, json=body)

    with caplog.at_level(logging.ERROR), pytest.raises(UnavailableError):
        await costs.estimate(MODEL, OPTIONS, 40)

    assert [r.getMessage() for r in caplog.records] == ["model.media_estimate_unreadable"]
