"""Yaklaşık kredi: kullanım senaryosu sahte model ve billing'le, uç gerçek FastAPI'yle."""

import uuid
from collections.abc import AsyncIterator, Mapping
from datetime import UTC, datetime
from typing import Any

import pytest
from codit_platform.problems import add_problem_handlers
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient

from media_jobs_service.api.estimates import estimates_router
from media_jobs_service.application.estimate_media import CACHE_FOR, EstimateMedia
from media_jobs_service.domain.job import PriceCopy
from media_jobs_service.ports.media_costs import MediaCost, ModelNotAvailableError
from media_jobs_service.ports.unavailable import UnavailableError

pytestmark = pytest.mark.anyio

MODEL, WORKSPACE = uuid.uuid4(), uuid.uuid4()
PRICE = PriceCopy("unit", None, None, "image", 4_000_000, None, None, 9_000_000, 3_900_000)


class FakeCosts:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.asked: list[tuple[uuid.UUID | None, dict[str, str], int | None]] = []

    async def estimate(
        self,
        model_id: uuid.UUID | None,
        options: Mapping[str, str],
        prompt_bytes: int | None,
        conversation_id: uuid.UUID | None = None,
    ) -> MediaCost:
        self.asked.append((model_id, dict(options), prompt_bytes))
        if self.error is not None:
            raise self.error
        return MediaCost(MODEL, "gpt-image-1", "1024x1024", 1024, 1024, PRICE)


class FakeQuotes:
    async def to_millicredits(self, cost: int) -> int:
        return -(-cost // 100)


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 21, 12, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


async def test_tipik_tutar_ve_en_buyuk_rezerv_krediyle_doner() -> None:
    costs = FakeCosts()

    estimate = await EstimateMedia(costs, FakeQuotes(), now=Clock())(None, "square", "low")

    # Metin bilinmediği için model en uzun metinle hesaplar.
    assert costs.asked == [(None, {"aspect": "square", "quality": "low"}, None)]
    assert (estimate.model_id, estimate.estimated_cost, estimate.max_reserved_cost) == (
        MODEL,
        3_900_000,
        9_000_000,
    )
    assert (estimate.estimated_millicredits, estimate.max_reserved_millicredits) == (
        39_000,
        90_000,
    )


async def test_ayni_secenek_kisa_sure_onbellekten_gelir() -> None:
    costs, clock = FakeCosts(), Clock()
    estimate = EstimateMedia(costs, FakeQuotes(), now=clock)

    await estimate(None, "square", "low")
    await estimate(None, "square", "low")
    await estimate(None, "portrait", "low")
    clock.now += CACHE_FOR
    await estimate(None, "square", "low")

    assert len(costs.asked) == 3


async def test_hata_onbellege_girmez() -> None:
    costs = FakeCosts(UnavailableError("model"))
    estimate = EstimateMedia(costs, FakeQuotes(), now=Clock())

    for _ in range(2):
        with pytest.raises(UnavailableError):
            await estimate(None, "square", "low")

    assert len(costs.asked) == 2


class _Verifier:
    async def verify(self, token: str) -> dict[str, Any]:
        return {"sub": "kc", "uid": str(uuid.uuid4()), "wids": [str(WORKSPACE)], "roles": []}


@pytest.fixture
def costs() -> FakeCosts:
    return FakeCosts()


@pytest.fixture
async def client(costs: FakeCosts) -> AsyncIterator[AsyncClient]:
    app = FastAPI()
    app.include_router(estimates_router(EstimateMedia(costs, FakeQuotes(), now=Clock())))
    add_problem_handlers(app)
    app.state.token_verifier = _Verifier()
    async with AsyncClient(
        transport=ASGITransport(app),
        base_url="http://media-jobs",
        headers={"Authorization": "Bearer t-1"},
    ) as client:
        yield client


def _url(workspace_id: uuid.UUID = WORKSPACE, /, **query: str) -> str:
    params = {"kind": "image", "aspect": "landscape", "quality": "medium"} | query
    return f"/v1/workspaces/{workspace_id}/media/estimate?" + "&".join(
        f"{name}={value}" for name, value in params.items()
    )


async def test_uc_tutari_sozlesmedeki_bicimde_doner(client: AsyncClient, costs: FakeCosts) -> None:
    response = await client.get(_url(model_id=str(MODEL)))

    assert response.status_code == 200
    assert response.json() == {
        "model_id": str(MODEL),
        "kind": "image",
        "options": {"aspect": "landscape", "quality": "medium"},
        "estimated_cost": 3_900_000,
        "estimated_millicredits": 39_000,
        "max_reserved_cost": 9_000_000,
        "max_reserved_millicredits": 90_000,
    }
    assert costs.asked[0][0] == MODEL


async def test_baskasinin_calisma_alani_yok_gibi_gorunur(client: AsyncClient) -> None:
    response = await client.get(_url(uuid.uuid4()))

    assert (response.status_code, response.json()["code"]) == (404, "not_found")


@pytest.mark.parametrize(
    ("error", "status", "code"),
    [
        (ModelNotAvailableError(), 422, "model_not_available"),
        (UnavailableError("billing"), 503, "service_unavailable"),
    ],
)
async def test_hatalar_problem_olarak_doner(
    client: AsyncClient, costs: FakeCosts, error: Exception, status: int, code: str
) -> None:
    costs.error = error

    response = await client.get(_url())

    assert (response.status_code, response.json()["code"]) == (status, code)


@pytest.mark.parametrize("query", [{"quality": "high"}, {"aspect": "panorama"}, {"kind": "video"}])
async def test_gecersiz_secenek_reddedilir(client: AsyncClient, query: dict[str, str]) -> None:
    response = await client.get(_url(**query))

    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")


async def test_giris_yapmayan_soramaz(client: AsyncClient) -> None:
    response = await client.get(_url(), headers={"Authorization": ""})

    assert response.status_code == 401
