"""Görselin hangi anahtarla gideceği ve reddedilen anahtarın dinlenmesi."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from fake_provider_keys import InMemoryKeys, InMemoryRests
from fastapi import FastAPI
from fastapi.testclient import TestClient

from model_service.application.choose_key import KeyChooser
from model_service.application.estimate_media import EstimateMedia
from model_service.application.report_media_key import ReportMediaKey
from model_service.domain.image_options import ImageOption, OptionKey
from model_service.domain.managed_model import PriceAmounts
from model_service.domain.media_cost import MediaCost, MediaModel, MediaNotAvailableError
from model_service.domain.provider_key import KeySlot, SavedKey

pytestmark = pytest.mark.anyio
NOW = datetime(2026, 12, 25, 9, 0, tzinfo=UTC)
MODEL = uuid.uuid4()
URL = "/internal/media/key-failures"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _key(number: int, *, is_active: bool = True) -> tuple[KeySlot, SavedKey]:
    return KeySlot("openai", number), SavedKey(uuid.uuid4(), f"Hesap {number}", None, is_active)


FIRST, SECOND = _key(1), _key(2)


class _Catalog:
    async def rule_model_id(self, task_type: str) -> uuid.UUID | None:
        return MODEL

    async def model(self, model_id: uuid.UUID, key: OptionKey) -> MediaModel | None:
        option = ImageOption("square", "low", 1024, 1024, 272, True)
        price = PriceAmounts(500_000_000, 3_000_000_000, None, None, None, None)
        name = "openai/gpt-image"
        return MediaModel(model_id, "openai", name, "image", "active", price, option)


class _Images:
    def __init__(self, *keys: tuple[KeySlot, SavedKey]) -> None:
        self.rests = InMemoryRests()
        chooser = KeyChooser(InMemoryKeys(*keys), self.rests)
        self.estimate = EstimateMedia(_Catalog(), chooser)
        self.report = ReportMediaKey(chooser)

    async def cost(self, conversation_id: uuid.UUID | None = None) -> MediaCost:
        return await self.estimate(None, "square", "low", 40, conversation_id)


async def test_gorseller_anahtarlara_yayilir_ve_sohbet_ayni_anahtarda_kalir() -> None:
    images = _Images(FIRST, SECOND)
    used = set()
    for _ in range(40):
        conversation = uuid.uuid4()
        cost = await images.cost(conversation)
        assert await images.cost(conversation) == cost
        used.add((cost.key_id, cost.gateway_model_name))

    assert used == {(FIRST[1].id, "openai/gpt-image"), (SECOND[1].id, "openai-2/gpt-image")}


async def test_reddedilen_anahtardan_sonraki_gorsel_digeriyle_gider() -> None:
    images = _Images(FIRST, SECOND)
    await images.report(FIRST[1].id, "openai/gpt-image", 401)

    assert (await images.cost()).key_id == SECOND[1].id


@pytest.mark.parametrize(
    ("status", "model"), [(401, None), (402, None), (403, "gpt-image"), (404, "gpt-image")]
)
async def test_modeli_acmayan_anahtar_yalnizca_o_modelde_dinlenir(
    status: int, model: str | None
) -> None:
    images = _Images(FIRST, SECOND)

    await images.report(SECOND[1].id, "openai-2/gpt-image", status)

    assert images.rests.rests == [(SECOND[1].id, model)]


async def test_butun_anahtarlar_kapaliysa_gorsel_uretilmez() -> None:
    with pytest.raises(MediaNotAvailableError) as refused:
        await _Images(_key(1, is_active=False)).cost()

    assert refused.value.reason == "no_key"


class _Caller:
    def __init__(self, service: str) -> None:
        self._service = service

    async def verify(self, token: str) -> dict[str, Any]:
        return {"azp": self._service}


@pytest.mark.parametrize(
    ("service", "status", "expected"),
    [("media-jobs", 401, 204), ("media-jobs", 429, 422), ("chat", 401, 403)],
)
def test_bildirim_ucu(
    admin_app: FastAPI, admin_client: TestClient, service: str, status: int, expected: int
) -> None:
    """Testte Redis yoktur, bildirim yine kabul edilir."""
    admin_app.state.token_verifier = _Caller(service)
    body = {"key_id": str(uuid.uuid4()), "gateway_model_name": "openai/m", "status": status}

    assert admin_client.post(URL, json=body).status_code == expected
