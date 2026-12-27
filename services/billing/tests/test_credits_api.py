"""Kalan kredi ve kredi hareketleri uçları: gerçek uygulama ve PostgreSQL ile."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx2 import AsyncClient
from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

from billing_service.adapters.credit_ledger import SqlCreditLedger
from billing_service.adapters.tables import (
    credit_grants,
    credit_reservations,
    credit_transactions,
    deleted_accounts,
)
from billing_service.adapters.workspace import lock_workspace
from billing_service.domain.credits import WorkspaceClosedError

pytestmark = pytest.mark.anyio

WORKSPACE = uuid.UUID("018f0000-0000-7000-8000-000000000002")
CREDITS = f"/v1/workspaces/{WORKSPACE}/credits"
ADMIN_CREDITS = f"/v1/admin{CREDITS.removeprefix('/v1')}"
ENTRIES = f"/v1/admin/workspaces/{WORKSPACE}/credit-entries"
NOW = datetime.now(UTC)


async def _grant(engine: AsyncEngine, **changes: Any) -> uuid.UUID:
    values = {
        "id": uuid.uuid4(),
        "workspace_id": WORKSPACE,
        "source": "adjustment",
        "amount_millicredits": 100_000,
        "granted_at": NOW - timedelta(days=10),
    } | changes
    async with engine.begin() as connection:
        await connection.execute(insert(credit_grants).values(values))
    return uuid.UUID(str(values["id"]))


async def _reserve(engine: AsyncEngine, **changes: Any) -> uuid.UUID:
    values = {
        "id": uuid.uuid4(),
        "workspace_id": WORKSPACE,
        "source": "chat",
        "ref_id": uuid.uuid4(),
        "is_free": False,
        "estimated_millicredits": 30_000,
        "status": "open",
        "created_at": NOW - timedelta(hours=1),
        "expires_at": NOW + timedelta(minutes=15),
    } | changes
    async with engine.begin() as connection:
        await connection.execute(insert(credit_reservations).values(values))
    return uuid.UUID(str(values["id"]))


async def _spend(engine: AsyncEngine, grant: uuid.UUID, amount: int, **changes: Any) -> None:
    values = {"workspace_id": WORKSPACE, "grant_id": grant, "type": "revoke"} | changes
    async with engine.begin() as connection:
        await connection.execute(
            insert(credit_transactions).values(amount_millicredits=-amount, **values)
        )


async def _close(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            insert(deleted_accounts).values(workspace_id=WORKSPACE, user_id=uuid.uuid4())
        )


async def _count_grants(engine: AsyncEngine) -> int:
    async with engine.connect() as connection:
        return (
            await connection.execute(select(func.count()).select_from(credit_grants))
        ).scalar_one()


async def test_yeni_uye_ilk_istekte_500_kredi_gorur(member: AsyncClient) -> None:
    response = await member.get(CREDITS)

    assert response.status_code == 200
    assert response.json() == {
        "available_millicredits": 500_000,
        "reserved_millicredits": 0,
        "credits_per_usd": 1000,
        "next_expiry": None,
    }


async def test_hos_geldin_kredisi_bir_kez_yazilir(member: AsyncClient, engine: AsyncEngine) -> None:
    for _ in range(3):
        await member.get(CREDITS)

    assert await _count_grants(engine) == 1


async def test_ayni_anda_20_istek_tek_hos_geldin_kredisi_yazar(
    member: AsyncClient, engine: AsyncEngine
) -> None:
    responses = await asyncio.gather(*(member.get(CREDITS) for _ in range(20)))

    assert {r.status_code for r in responses} == {200}
    assert {r.json()["available_millicredits"] for r in responses} == {500_000}
    assert await _count_grants(engine) == 1


async def test_hos_geldin_kredisi_bitince_yeniden_yazilmaz(
    member: AsyncClient, engine: AsyncEngine
) -> None:
    grant = await _grant(engine, source="trial", source_ref=WORKSPACE, amount_millicredits=500_000)
    await _spend(engine, grant, 500_000)

    assert (await member.get(CREDITS)).json()["available_millicredits"] == 0


async def test_bakiye_hareketlerden_ve_rezervlerden_hesaplanir(
    admin: AsyncClient, engine: AsyncEngine
) -> None:
    grant = await _grant(engine)
    await _spend(engine, grant, 10_000)
    await _spend(engine, grant, 5_000)
    await _reserve(engine)

    body = (await admin.get(ADMIN_CREDITS)).json()

    assert (body["available_millicredits"], body["reserved_millicredits"]) == (55_000, 30_000)


async def test_suresi_dolan_kredi_ve_rezerv_sayilmaz(
    admin: AsyncClient, engine: AsyncEngine
) -> None:
    await _grant(engine, amount_millicredits=70_000)
    await _grant(engine, expires_at=NOW - timedelta(minutes=1))
    # Gece işi henüz kapatmadığı için durumu hâlâ açık.
    await _reserve(engine, expires_at=NOW - timedelta(minutes=1))
    await _reserve(engine, status="cancelled", closed_at=NOW)

    body = (await admin.get(ADMIN_CREDITS)).json()

    assert (body["available_millicredits"], body["reserved_millicredits"]) == (70_000, 0)


async def test_ilk_dolacak_kredi_kalaniyla_gorunur(admin: AsyncClient, engine: AsyncEngine) -> None:
    ends = datetime(2099, 1, 1, tzinfo=UTC)
    grant = await _grant(engine, expires_at=ends)
    await _grant(engine, expires_at=ends + timedelta(days=1))
    await _spend(engine, grant, 40_000)

    body = (await admin.get(ADMIN_CREDITS)).json()

    assert body["next_expiry"] == {
        "expires_at": "2099-01-01T00:00:00Z",
        "amount_millicredits": 60_000,
    }


async def test_yoneticinin_bakmasi_kredi_yazmaz(admin: AsyncClient, engine: AsyncEngine) -> None:
    body = (await admin.get(ADMIN_CREDITS)).json()

    assert body == {
        "available_millicredits": 0,
        "reserved_millicredits": 0,
        "credits_per_usd": 1000,
        "next_expiry": None,
    }
    assert await _count_grants(engine) == 0


async def test_baska_alanin_kredisi_karismaz(admin: AsyncClient, engine: AsyncEngine) -> None:
    other = uuid.uuid4()
    await _grant(engine, workspace_id=other)
    await _reserve(engine, workspace_id=other)

    assert (await admin.get(ADMIN_CREDITS)).json()["available_millicredits"] == 0
    assert (await admin.get(ENTRIES)).json()["items"] == []


async def test_uye_baska_alani_goremez(member: AsyncClient, engine: AsyncEngine) -> None:
    response = await member.get(f"/v1/workspaces/{uuid.uuid4()}/credits")

    assert (response.status_code, response.json()["code"]) == (404, "not_found")
    assert await _count_grants(engine) == 0


@pytest.mark.parametrize("had_credit", [True, False])
async def test_silinmis_hesap_404_alir(
    member: AsyncClient, engine: AsyncEngine, had_credit: bool
) -> None:
    if had_credit:
        await _grant(engine, source="trial", source_ref=WORKSPACE)
    await _close(engine)

    response = await member.get(CREDITS)

    assert (response.status_code, response.json()["code"]) == (404, "not_found")
    assert await _count_grants(engine) == int(had_credit)


async def test_kilit_beklenirken_silinen_hesaba_kredi_yazilmaz(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await lock_workspace(connection, WORKSPACE)
        waiting = asyncio.create_task(SqlCreditLedger(engine).ensure_welcome(WORKSPACE))
        await asyncio.sleep(0.5)
        assert not waiting.done()
        await connection.execute(
            insert(deleted_accounts).values(workspace_id=WORKSPACE, user_id=uuid.uuid4())
        )

    with pytest.raises(WorkspaceClosedError):
        await waiting
    assert await _count_grants(engine) == 0


async def test_hareketler_en_yeniden_eskiye_doner(admin: AsyncClient, engine: AsyncEngine) -> None:
    ends = datetime(2099, 1, 1, tzinfo=UTC)
    grant = await _grant(engine, note="Telafi", expires_at=ends)
    settled = {"status": "settled", "actual_millicredits": 44, "uncovered_millicredits": 0}
    reservation = await _reserve(engine, closed_at=NOW, **settled)
    await _spend(engine, grant, 44, type="spend", reservation_id=reservation, created_at=NOW)

    spent, given = (await admin.get(ENTRIES)).json()["items"]

    assert spent | {"id": None, "created_at": None} == {
        "id": None,
        "type": "spend",
        "amount_millicredits": -44,
        "grant_id": str(grant),
        "source": "adjustment",
        "remaining_millicredits": None,
        "spent_on": "chat",
        "note": None,
        "expires_at": None,
        "created_at": None,
    }
    assert given | {"created_at": None} == {
        "id": str(grant),
        "type": "grant",
        "amount_millicredits": 100_000,
        "grant_id": str(grant),
        "source": "adjustment",
        "remaining_millicredits": 99_956,
        "spent_on": None,
        "note": "Telafi",
        "expires_at": "2099-01-01T00:00:00Z",
        "created_at": None,
    }


async def test_ayni_anda_yazilan_hareketler_sayfa_sinirinda_kaybolmaz(
    admin: AsyncClient, engine: AsyncEngine
) -> None:
    grant = await _grant(engine)
    for amount in (1, 2, 3, 4):
        await _spend(engine, grant, amount, created_at=NOW)

    pages: list[list[int]] = []
    cursor = None
    while not pages or cursor:
        params = {"limit": "2"} | ({} if cursor is None else {"cursor": cursor})
        page = (await admin.get(ENTRIES, params=params)).json()
        pages.append([item["amount_millicredits"] for item in page["items"]])
        cursor = page["next_cursor"]

    assert [len(page) for page in pages] == [2, 2, 1]
    assert sorted(amount for page in pages for amount in page) == [-4, -3, -2, -1, 100_000]


@pytest.mark.parametrize(
    ("params", "amounts"),
    [
        ({"type": "grant"}, [100]),
        ({"type": ["spend", "revoke"]}, [-2, -1]),
        ({"from": "2027-01-21"}, [-2]),
        ({"to": "2027-01-20"}, [-1, 100]),
        ({"type": "spend", "to": "2027-01-20"}, []),
    ],
)
async def test_hareketler_ture_ve_gune_gore_suzulur(
    admin: AsyncClient, engine: AsyncEngine, params: dict[str, Any], amounts: list[int]
) -> None:
    # İstanbul'da 21 Ocak, UTC'de 20 Ocak 21.00'de başlar.
    midnight = datetime(2027, 1, 20, 21, tzinfo=UTC)
    before = midnight - timedelta(seconds=1)
    grant = await _grant(engine, amount_millicredits=100, granted_at=before - timedelta(hours=1))
    await _spend(engine, grant, 1, created_at=before)
    settled = {"status": "settled", "actual_millicredits": 2, "uncovered_millicredits": 0}
    reservation = await _reserve(engine, closed_at=NOW, **settled)
    await _spend(engine, grant, 2, type="spend", reservation_id=reservation, created_at=midnight)

    items = (await admin.get(ENTRIES, params=params)).json()["items"]

    assert [item["amount_millicredits"] for item in items] == amounts


async def test_bozuk_imlec_422_alir(admin: AsyncClient) -> None:
    response = await admin.get(ENTRIES, params={"cursor": "bozuk"})

    assert (response.status_code, response.json()["code"]) == (422, "validation_failed")


@pytest.mark.parametrize("url", [ADMIN_CREDITS, ENTRIES])
async def test_yonetici_olmayan_403_alir(member: AsyncClient, url: str) -> None:
    response = await member.get(url)

    assert (response.status_code, response.json()["code"]) == (403, "forbidden")


@pytest.mark.parametrize("url", [CREDITS, ADMIN_CREDITS, ENTRIES])
async def test_tokensiz_istek_401_alir(admin: AsyncClient, url: str) -> None:
    del admin.headers["Authorization"]

    assert (await admin.get(url)).status_code == 401
