"""Tutarın kredi karşılığı (quoteCost): gerçek uygulamayla."""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

import pytest
from httpx2 import AsyncClient

pytestmark = pytest.mark.anyio

type SignIn = Callable[..., AbstractAsyncContextManager[AsyncClient]]

URL = "/internal/quotes"


@pytest.mark.parametrize(
    ("cost", "millicredits"),
    [(0, 0), (100, 1), (101, 2), (4_000_000, 40_000)],
)
async def test_tutar_milikrediye_yukari_yuvarlanir(
    sign_in: SignIn, cost: int, millicredits: int
) -> None:
    async with sign_in(service="media-jobs") as client:
        response = await client.post(URL, json={"estimated_cost": cost})

    assert response.status_code == 200
    assert response.json() == {"estimated_millicredits": millicredits}


@pytest.mark.parametrize("service", ["chat", "usage"])
async def test_yalnizca_media_jobs_sorabilir(sign_in: SignIn, service: str) -> None:
    async with sign_in(service=service) as client:
        response = await client.post(URL, json={"estimated_cost": 100})

    assert response.status_code == 403


async def test_uye_soramaz(sign_in: SignIn) -> None:
    async with sign_in() as client:
        response = await client.post(URL, json={"estimated_cost": 100})

    assert response.status_code == 403


@pytest.mark.parametrize("cost", [-1, 100_000_000_001, "10"])
async def test_gecersiz_tutar_reddedilir(sign_in: SignIn, cost: object) -> None:
    async with sign_in(service="media-jobs") as client:
        response = await client.post(URL, json={"estimated_cost": cost})

    assert response.status_code == 422
