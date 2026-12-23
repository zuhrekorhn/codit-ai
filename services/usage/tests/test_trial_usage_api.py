"""GET /v1/admin/usage/trials: gerçek uygulama ve PostgreSQL ile."""

import uuid
from collections.abc import Callable
from typing import Any

import pytest
from httpx2 import AsyncClient

pytestmark = pytest.mark.anyio

URL = "/v1/admin/usage/trials"
TRIED = "model.tried.v1/valid-answered"
TIMEOUT = "model.tried.v1/valid-timeout"
SCRIPT = "model.tried.v1/valid-script"
MEMBER = "message.completed.v1/valid-member-auto"
LUNA, FAKE = (str(uuid.UUID(int=number)) for number in (1, 2))
DAY = {"from": "2026-12-10", "to": "2026-12-10"}

type Send = Callable[..., Any]


async def _get(client: AsyncClient, url: str, **params: Any) -> dict[str, Any]:
    response = await client.get(url, params=DAY | params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_her_is_ve_her_olcum_ayri_satirdir(admin_client: AsyncClient, send: Send) -> None:
    await send(MEMBER, cost=9_000)
    await send(TRIED, cost=10)
    await send(TIMEOUT)
    await send(TRIED, purpose="route", cost=1)
    await send(SCRIPT, run_name="Uzun", cost=300, input_tokens=7)
    await send(SCRIPT, "2026-12-10T11:00:00Z", run_name="Uzun", cost=400, input_tokens=8)
    await send(SCRIPT, run_name="Kısa", cost=50)
    await send(SCRIPT, "2026-12-11T09:00:00Z", run_name="Ertesi gün", cost=5)

    items = (await _get(admin_client, URL))["items"]

    rows = [
        (row["origin"], row["run_name"], row["request_count"], row["total_cost"]) for row in items
    ]
    assert rows == [
        ("script", "Uzun", 2, 700),
        ("script", "Kısa", 1, 50),
        ("admin", None, 2, 10),
        ("route", None, 1, 1),
    ]
    assert (items[0]["input_tokens"], items[0]["first_at"], items[0]["last_at"]) == (
        15,
        "2026-12-10T09:00:00Z",
        "2026-12-10T11:00:00Z",
    )
    assert (items[2]["failed_count"], items[2]["unknown_cost_count"]) == (1, 1)
    # Dashboard'daki tutarla aynıdır.
    totals = (await _get(admin_client, "/v1/admin/usage/summary"))["totals"]
    assert totals["admin_cost"] == sum(row["total_cost"] for row in items)


async def test_sahte_model_cikarilabilir(admin_client: AsyncClient, send: Send) -> None:
    await send(TRIED, model_id=LUNA, cost=10)
    await send(TRIED, model_id=FAKE, cost=20)

    (row,) = (await _get(admin_client, URL, exclude_model_id=FAKE))["items"]

    assert row["total_cost"] == 10


async def test_bir_olcumun_istekleri_listelenir(admin_client: AsyncClient, send: Send) -> None:
    await send(SCRIPT, run_name="Uzun", cost=300)
    await send(SCRIPT, run_name="Kısa", cost=50)

    items = (await _get(admin_client, "/v1/admin/usage/requests", run_name="Uzun"))["items"]

    assert [(item["origin"], item["cost"]) for item in items] == [("script", 300)]


async def test_yonetici_olmayan_goremez(sign_in: Any) -> None:
    async with sign_in("user") as client:
        assert (await client.get(URL, params=DAY)).status_code == 403
