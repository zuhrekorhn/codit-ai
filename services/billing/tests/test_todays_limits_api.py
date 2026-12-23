"""chat'in "bugünün sınırı doldu mu" sorusu: gerçek uygulama ve PostgreSQL ile."""

from datetime import UTC, datetime

import pytest
from httpx2 import AsyncClient
from sqlalchemy import insert, update
from sqlalchemy.ext.asyncio import AsyncEngine

from billing_service.adapters.tables import daily_spending, spending_limits
from billing_service.domain.daily_spending import spending_day

pytestmark = pytest.mark.anyio

URL = "/internal/spending-limits/today"


async def _spent(engine: AsyncEngine, *, total: int, free: int, reserved: int = 0) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            update(spending_limits).values(
                total_limit_cost=100, free_limit_cost=40, free_workspace_limit_cost=10
            )
        )
        await connection.execute(
            insert(daily_spending).values(
                day=spending_day(datetime.now(UTC)),
                total_spent_cost=total,
                total_reserved_cost=reserved,
                free_spent_cost=free,
            )
        )


@pytest.mark.parametrize(
    ("total", "free", "expected"),
    [(99, 39, (False, False)), (60, 40, (False, True)), (100, 0, (True, False))],
    ids=["yer var", "ücretsiz dolu", "genel dolu"],
)
async def test_yalnizca_dolan_sinir_dolu_gorunur(
    chat: AsyncClient, engine: AsyncEngine, total: int, free: int, expected: tuple[bool, bool]
) -> None:
    await _spent(engine, total=total, free=free)

    body = (await chat.get(URL)).json()

    assert (body["is_total_full"], body["is_free_full"]) == expected


async def test_suren_isler_siniri_doldurmaz(chat: AsyncClient, engine: AsyncEngine) -> None:
    """O işler bitince yer açılabilir, mesaj da o arada kabul edilebilir."""
    await _spent(engine, total=10, free=0, reserved=90)

    assert (await chat.get(URL)).json() == {"is_total_full": False, "is_free_full": False}


async def test_uye_soramaz(member: AsyncClient) -> None:
    assert (await member.get(URL)).status_code == 403
