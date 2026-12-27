"""Kredi oranının ayarı: gerçek uygulama ve PostgreSQL ile."""

import uuid
from typing import Any, get_args

import pytest
from httpx2 import AsyncClient

from billing_service.domain.credit_rate import CreditsPerUsd

pytestmark = pytest.mark.anyio

URL = "/v1/admin/billing/credit-rate"
LOGS = "/v1/admin/billing/audit-logs"
WORKSPACE = uuid.UUID("018f0000-0000-7000-8000-000000000002")
CREDITS = f"/v1/workspaces/{WORKSPACE}/credits"


async def test_baslangicta_1_dolar_1000_kredi(admin: AsyncClient) -> None:
    assert (await admin.get(URL)).json() == {"credits_per_usd": 1000}


@pytest.mark.parametrize("rate", get_args(CreditsPerUsd))
async def test_oran_degisince_bakiyenin_degeri_ayni_kalir(
    admin: AsyncClient, member: AsyncClient, rate: int
) -> None:
    before = (await member.get(CREDITS)).json()

    answer = await admin.put(URL, json={"credits_per_usd": rate})

    assert (answer.status_code, answer.json()) == (200, {"credits_per_usd": rate})
    assert (await member.get(CREDITS)).json() == before | {"credits_per_usd": rate}
    # 1 tam kredi tam sayı milikredidir, panelden girilen miktar yuvarlanmaz.
    assert 1_000_000 % rate == 0


async def test_oran_degisince_mesajin_ayirdigi_yer_ayni_kalir(
    admin: AsyncClient, member: AsyncClient, chat: AsyncClient
) -> None:
    await admin.put(URL, json={"credits_per_usd": 5000})
    body = {
        "source": "chat",
        "ref_id": str(uuid.uuid4()),
        "workspace_id": str(WORKSPACE),
        "trial_session_id": None,
        "kind": None,
        "estimated_cost": 1_000_000,
        "max_duration_seconds": 300,
    }

    assert (await chat.post("/internal/reservations", json=body)).status_code == 200

    assert (await member.get(CREDITS)).json()["reserved_millicredits"] == 10_000


async def test_degisiklik_kredi_konusunda_denetim_kaydina_yazilir(admin: AsyncClient) -> None:
    await admin.put(URL, json={"credits_per_usd": 2000})
    await admin.put(URL, json={"credits_per_usd": 2000})

    # İkinci istek bir şey değiştirmedi.
    [log] = (await admin.get(LOGS, params={"topic": "credits"})).json()["items"]
    assert log["action"] == "credit_rate.updated"
    assert (log["before"], log["after"]) == ({"credits_per_usd": 1000}, {"credits_per_usd": 2000})


@pytest.mark.parametrize("rate", [0, -1000, 1500, 3000, "1000", True, None])
async def test_listede_olmayan_oran_kaydedilmez(admin: AsyncClient, rate: Any) -> None:
    answer = await admin.put(URL, json={"credits_per_usd": rate})

    assert answer.status_code == 422
    assert (await admin.get(URL)).json() == {"credits_per_usd": 1000}


async def test_yonetici_olmayan_goremez_ve_degistiremez(member: AsyncClient) -> None:
    assert (await member.get(URL)).status_code == 403
    assert (await member.put(URL, json={"credits_per_usd": 2000})).status_code == 403
