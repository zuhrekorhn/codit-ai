"""GET /v1/admin/usage/keys: gerçek uygulama ve PostgreSQL ile. Kayıtlar olaylarla yazılır."""

import uuid
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

import pytest
from httpx2 import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from usage_service.adapters.tables import usage_records

pytestmark = pytest.mark.anyio

URL = "/v1/admin/usage/keys"
DAYS = {"from": "2026-12-10", "to": "2026-12-11"}
MEMBER = "message.completed.v1/valid-member-auto"
FAILED = "message.failed.v1/valid-member-after-fallback"
SUMMARY = "model.tried.v1/valid-answered"
FIRST, SECOND = str(uuid.UUID(int=1)), str(uuid.UUID(int=2))

type Send = Callable[..., Any]
type SignIn = Callable[..., AbstractAsyncContextManager[AsyncClient]]


def _split(**costs: int) -> list[dict[str, Any]]:
    names = {"first": FIRST, "second": SECOND}
    return [{"key_id": names[name], "cost": cost} for name, cost in costs.items()]


async def test_harcama_anahtar_basina_toplanir(admin_client: AsyncClient, send: Send) -> None:
    await send(MEMBER, key_costs=_split(first=1_000))
    await send(FAILED, key_costs=_split(second=400, first=50))
    await send(SUMMARY, "2026-12-11T09:00:00Z", key_costs=_split(second=2_000))
    await send(MEMBER, "2026-12-12T09:00:00Z", key_costs=_split(first=9_000))
    # Anahtarı bilinmeyen istek listeye girmez.
    await send(MEMBER)

    response = await admin_client.get(URL, params=DAYS)

    assert response.status_code == 200
    assert response.json() == {
        "items": [
            {"key_id": SECOND, "total_cost": 2_400},
            {"key_id": FIRST, "total_cost": 1_050},
        ]
    }


async def test_ham_kayit_bolunen_tutari_saklar(engine: AsyncEngine, send: Send) -> None:
    await send(FAILED, key_costs=_split(first=9_000, second=12_000))

    async with engine.connect() as connection:
        record = (await connection.execute(select(usage_records))).one()
    assert record.key_costs == _split(first=9_000, second=12_000)


async def test_yonetici_olmayan_goremez(sign_in: SignIn) -> None:
    async with sign_in("user") as client:
        assert (await client.get(URL, params=DAYS)).status_code == 403
