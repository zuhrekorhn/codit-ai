"""Hoş geldin kredisinin ayarı: gerçek uygulama ve PostgreSQL ile."""

import asyncio
import uuid
from typing import Any

import pytest
from httpx2 import AsyncClient, Response
from sqlalchemy import Table, select
from sqlalchemy.ext.asyncio import AsyncEngine

from billing_service.adapters.tables import credit_grants, welcome_skips

pytestmark = pytest.mark.anyio

URL = "/v1/admin/billing/welcome-credit"
LOGS = "/v1/admin/billing/audit-logs"
WORKSPACE = uuid.UUID("018f0000-0000-7000-8000-000000000002")
CREDITS = f"/v1/workspaces/{WORKSPACE}/credits"


async def _set(admin: AsyncClient, *, on: Any = True, credits_: Any = 500) -> Response:
    amount = credits_ * 1000 if isinstance(credits_, int) else credits_
    body = {"is_enabled": on, "amount_millicredits": amount, "credits_per_usd": 1000}
    return await admin.put(URL, json=body)


async def _available(member: AsyncClient) -> int:
    return int((await member.get(CREDITS)).json()["available_millicredits"])


async def _rows(engine: AsyncEngine, table: Table) -> list[dict[str, Any]]:
    async with engine.connect() as connection:
        return [dict(row) for row in (await connection.execute(select(table))).mappings()]


async def _ask(chat: AsyncClient, estimated_cost: int = 1_000_000) -> Response:
    body = {
        "source": "chat",
        "ref_id": str(uuid.uuid4()),
        "workspace_id": str(WORKSPACE),
        "trial_session_id": None,
        "kind": None,
        "estimated_cost": estimated_cost,
        "max_duration_seconds": 300,
    }
    return await chat.post("/internal/reservations", json=body)


async def test_baslangicta_acik_ve_500_kredi(admin: AsyncClient) -> None:
    assert (await admin.get(URL)).json() == {
        "is_enabled": True,
        "amount_millicredits": 500_000,
        "credits_per_usd": 1000,
    }


async def test_yeni_miktar_sonra_gelen_uyeye_verilir(
    admin: AsyncClient, member: AsyncClient
) -> None:
    answer = await _set(admin, credits_=200)

    assert (answer.status_code, answer.json()["amount_millicredits"]) == (200, 200_000)
    assert await _available(member) == 200_000


async def test_verilmis_kredi_ayar_degisince_ve_kapaninca_kalir(
    admin: AsyncClient, member: AsyncClient, chat: AsyncClient
) -> None:
    assert await _available(member) == 500_000
    await _set(admin, credits_=200)
    assert await _available(member) == 500_000
    await _set(admin, on=False)
    assert await _available(member) == 500_000
    assert (await _ask(chat)).status_code == 200


async def test_kapaliyken_gelen_uyeye_sonradan_acilinca_kredi_yazilmaz(
    admin: AsyncClient, member: AsyncClient, chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _set(admin, on=False)
    assert await _available(member) == 0

    await _set(admin, on=True)

    assert await _available(member) == 0
    assert (await _ask(chat)).status_code == 402
    assert await _rows(engine, credit_grants) == []


async def test_ilk_istegi_mesaj_olan_uye_de_kapaliyken_gelmis_sayilir(
    admin: AsyncClient, member: AsyncClient, chat: AsyncClient
) -> None:
    """Yetersiz kredi hatası işlemi geri alır, üyenin kapalıyken geldiği yine de unutulmaz."""
    await _set(admin, on=False)
    assert (await _ask(chat)).status_code == 402

    await _set(admin, on=True)

    assert await _available(member) == 0


async def test_kapaliyken_gelen_uye_tek_satir_yazar(
    admin: AsyncClient, member: AsyncClient, engine: AsyncEngine
) -> None:
    await _set(admin, on=False)

    responses = await asyncio.gather(*(member.get(CREDITS) for _ in range(20)))

    assert {response.status_code for response in responses} == {200}
    assert [row["workspace_id"] for row in await _rows(engine, welcome_skips)] == [WORKSPACE]


async def test_degisiklik_kredi_konusunda_denetim_kaydina_yazilir(admin: AsyncClient) -> None:
    await _set(admin)
    await _set(admin, on=False)
    await _set(admin, on=False)

    logs = (await admin.get(LOGS, params={"topic": "credits"})).json()["items"]

    # Birinci ve üçüncü istek bir şey değiştirmedi.
    [log] = logs
    assert log["action"] == "welcome_credit.updated"
    assert (log["before"], log["after"]) == ({"is_enabled": True}, {"is_enabled": False})


@pytest.mark.parametrize("amount", [0, -1000, 10_000_001, "500000", 500_000.0])
async def test_gecersiz_miktar_kaydedilmez(admin: AsyncClient, amount: Any) -> None:
    body = {"is_enabled": True, "amount_millicredits": amount, "credits_per_usd": 1000}

    answer = await admin.put(URL, json=body)

    assert answer.status_code == 422
    assert [error["field"] for error in answer.json()["errors"]] == ["amount_millicredits"]
    assert (await admin.get(URL)).json()["amount_millicredits"] == 500_000


async def test_oran_o_sirada_degistiyse_ayar_kaydedilmez(admin: AsyncClient) -> None:
    await admin.put("/v1/admin/billing/credit-rate", json={"credits_per_usd": 2000})

    answer = await _set(admin, credits_=200)

    assert (answer.status_code, answer.json()["code"]) == (409, "credit_rate_changed")
    setting = (await admin.get(URL)).json()
    assert (setting["amount_millicredits"], setting["credits_per_usd"]) == (500_000, 2000)


async def test_yonetici_olmayan_goremez_ve_degistiremez(member: AsyncClient) -> None:
    assert (await member.get(URL)).status_code == 403
    assert (await _set(member)).status_code == 403
