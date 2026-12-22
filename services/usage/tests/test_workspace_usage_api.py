"""GET /v1/admin/usage/workspaces: gerçek uygulama ve PostgreSQL ile."""

import uuid
from collections.abc import Callable
from datetime import date
from typing import Any

import pytest
from httpx2 import AsyncClient
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from usage_service.adapters.tables import deleted_accounts
from usage_service.adapters.workspace_reports import SqlWorkspaceReports
from usage_service.domain.date_range import DateRange
from usage_service.domain.workspace_usage import with_others

pytestmark = pytest.mark.anyio

URL = "/v1/admin/usage/workspaces"
MEMBER = "message.completed.v1/valid-member-auto"
TRIAL = "message.completed.v1/valid-trial"
FAILED = "message.failed.v1/valid-member-after-fallback"
TRIED = "model.tried.v1/valid-answered"
DAY = {"from": "2026-12-10", "to": "2026-12-10"}
ZEYNEP, CAN = str(uuid.UUID(int=1)), str(uuid.UUID(int=2))
NOTHING = {"request_count": 0, "failed_count": 0, "total_cost": 0}

type Send = Callable[..., Any]


async def _read(client: AsyncClient, **params: Any) -> dict[str, Any]:
    response = await client.get(URL, params=DAY | params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def test_uye_misafir_ve_silinmis_hesap_ayrilir_toplam_ozete_esittir(
    admin_client: AsyncClient, send: Send
) -> None:
    leaver, space = str(uuid.uuid4()), str(uuid.uuid4())
    await send(MEMBER, workspace_id=CAN, cost=900)
    for _ in range(2):
        await send(MEMBER, workspace_id=ZEYNEP, cost=100)
    await send(FAILED, workspace_id=ZEYNEP, cost=10, platform_cost=0, cost_notes=[])
    await send(TRIAL, cost=30)
    await send(TRIED, cost=5_000)
    await send(MEMBER, workspace_id=space, user_id=leaver, cost=7)
    await send("user.deleted.v1/valid", user_id=leaver, workspace_ids=[space])

    body = await _read(admin_client)

    zeynep = {"workspace_id": ZEYNEP, "request_count": 3, "failed_count": 1, "total_cost": 210}
    can = {"workspace_id": CAN, "request_count": 1, "failed_count": 0, "total_cost": 900}
    assert body["members"] == [zeynep, can]
    assert body["other_members"] == NOTHING | {"member_count": 0}
    assert body["trial"] == {"request_count": 1, "failed_count": 0, "total_cost": 30}
    assert body["deleted"] == {"request_count": 1, "failed_count": 0, "total_cost": 7}
    totals = (await admin_client.get("/v1/admin/usage/summary", params=DAY)).json()["totals"]
    rows = [*body["members"], body["other_members"], body["trial"], body["deleted"]]
    assert sum(row["request_count"] for row in rows) == totals["request_count"]
    assert sum(row["failed_count"] for row in rows) == totals["failed_count"]
    assert sum(row["total_cost"] for row in rows) == totals["total_cost"] - totals["admin_cost"]


async def test_silmeden_sonra_gelen_kayit_kimligiyle_gorunmez(
    admin_client: AsyncClient, send: Send, engine: AsyncEngine
) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            insert(deleted_accounts).values(workspace_id=CAN, user_id=uuid.uuid4())
        )
    await send(MEMBER, workspace_id=CAN, cost=5)

    body = await _read(admin_client)

    assert body["members"] == []
    assert body["deleted"]["request_count"] == 1


async def test_listeye_girmeyen_uyeler_tek_satirda_toplanir(
    send: Send, engine: AsyncEngine
) -> None:
    await send(MEMBER, workspace_id=ZEYNEP, cost=1)
    await send(MEMBER, workspace_id=ZEYNEP, cost=1)
    await send(MEMBER, workspace_id=CAN, cost=40)
    await send(FAILED, workspace_id=str(uuid.uuid4()), cost=2, platform_cost=0, cost_notes=[])

    day = date(2026, 12, 10)
    usage = with_others(
        await SqlWorkspaceReports(engine).by_workspace(DateRange(day, day), limit=1)
    )

    assert [str(member.workspace_id) for member in usage.members] == [ZEYNEP]
    others = usage.other_members
    assert (others.member_count, others.request_count) == (2, 2)
    assert (others.failed_count, others.total_cost) == (1, 42)


async def test_istenmeyen_model_sayilmaz(admin_client: AsyncClient, send: Send) -> None:
    fake = str(uuid.uuid4())
    await send(MEMBER, model_id=fake)
    await send(TRIAL, model_id=fake)

    body = await _read(admin_client, exclude_model_id=fake)

    assert (body["members"], body["trial"]) == ([], NOTHING)
