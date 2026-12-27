"""Elle kredi verme ve geri alma uçları: gerçek uygulama ve PostgreSQL ile."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx2 import AsyncClient, Response
from sqlalchemy import Table, func, insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

from billing_service.adapters.tables import (
    audit_logs,
    credit_grants,
    credit_reservations,
    deleted_accounts,
)

pytestmark = pytest.mark.anyio

ADMIN = "018f0000-0000-7000-8000-000000000001"
WORKSPACE = "018f0000-0000-7000-8000-000000000002"
GRANTS = f"/v1/admin/workspaces/{WORKSPACE}/credit-grants"
CREDITS = f"/v1/admin/workspaces/{WORKSPACE}/credits"
LOGS = "/v1/admin/billing/audit-logs"
BODY = {"amount_millicredits": 100_000, "credits_per_usd": 1000, "note": "Ayşe Yılmaz için telafi"}
NOW = datetime.now(UTC)


async def _give(
    client: AsyncClient, key: uuid.UUID | None = None, url: str = GRANTS, **changes: Any
) -> Response:
    headers = {"Idempotency-Key": str(key or uuid.uuid4())}
    return await client.post(url, json=BODY | changes, headers=headers)


async def _revoke(client: AsyncClient, grant: str) -> Response:
    url = f"/v1/admin/billing/credit-grants/{grant}/revoke"
    return await client.post(url, json={"note": "Yanlış hesap"})


async def _insert(engine: AsyncEngine, table: Table, **values: Any) -> None:
    async with engine.begin() as connection:
        await connection.execute(insert(table).values(values))


async def _old_grant(engine: AsyncEngine, **changes: Any) -> str:
    id_ = uuid.uuid4()
    values = {
        "id": id_,
        "workspace_id": WORKSPACE,
        "source": "trial",
        "source_ref": uuid.uuid4(),
        "amount_millicredits": 500_000,
        "granted_at": NOW - timedelta(days=10),
    }
    await _insert(engine, credit_grants, **(values | changes))
    return str(id_)


async def _reserve(engine: AsyncEngine, amount: int, *, is_free: bool) -> None:
    await _insert(
        engine,
        credit_reservations,
        workspace_id=WORKSPACE,
        source="chat",
        ref_id=uuid.uuid4(),
        is_free=is_free,
        estimated_millicredits=amount,
        status="open",
        created_at=NOW,
        expires_at=NOW + timedelta(minutes=15),
    )


async def _close(engine: AsyncEngine) -> None:
    await _insert(engine, deleted_accounts, workspace_id=WORKSPACE, user_id=uuid.uuid4())


async def _count(engine: AsyncEngine, table: Table) -> int:
    async with engine.connect() as connection:
        found = await connection.execute(select(func.count()).select_from(table))
    return found.scalar_one()


async def _available(client: AsyncClient) -> int:
    available: int = (await client.get(CREDITS)).json()["available_millicredits"]
    return available


def _problem(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


async def test_verilen_kredi_bakiyeye_eklenir(admin: AsyncClient) -> None:
    response = await _give(admin, expires_at="2099-01-01T03:00:00+03:00")

    body = response.json()
    assert response.status_code == 201
    assert body | {"id": None, "grant_id": None, "created_at": None} == {
        "id": None,
        "type": "grant",
        "amount_millicredits": 100_000,
        "grant_id": None,
        "source": "adjustment",
        "remaining_millicredits": 100_000,
        "spent_on": None,
        "note": "Ayşe Yılmaz için telafi",
        "expires_at": "2099-01-01T00:00:00Z",
        "created_at": None,
    }
    assert body["id"] == body["grant_id"]
    assert await _available(admin) == 100_000


async def test_ayni_istek_tekrar_gelince_kredi_bir_kez_verilir(
    admin: AsyncClient, engine: AsyncEngine
) -> None:
    key = uuid.uuid4()

    responses = await asyncio.gather(*(_give(admin, key) for _ in range(5)))

    assert {r.status_code for r in responses} == {201}
    assert len({r.text for r in responses}) == 1
    assert await _available(admin) == 100_000
    assert await _count(engine, audit_logs) == 1


async def test_oran_o_sirada_degistiyse_kredi_verilmez(
    admin: AsyncClient, engine: AsyncEngine
) -> None:
    key = uuid.uuid4()
    assert (await _give(admin, key)).status_code == 201
    await admin.put("/v1/admin/billing/credit-rate", json={"credits_per_usd": 2000})

    assert _problem(await _give(admin)) == (409, "credit_rate_changed")
    # Cevabı yolda kaybolan ilk istek tekrar gelirse yine ilk cevabı alır.
    assert (await _give(admin, key)).status_code == 201
    assert await _count(engine, credit_grants) == 1


async def test_tekrar_gelen_istek_alan_kapansa_da_ilk_cevabi_alir(
    admin: AsyncClient, engine: AsyncEngine
) -> None:
    key = uuid.uuid4()
    first = await _give(admin, key)
    await _close(engine)

    assert (await _give(admin, key)).json() == first.json()


async def test_ayni_anahtar_baska_istekte_reddedilir(admin: AsyncClient) -> None:
    key = uuid.uuid4()
    await _give(admin, key)
    other = f"/v1/admin/workspaces/{uuid.uuid4()}/credit-grants"

    assert _problem(await _give(admin, key, amount_millicredits=1)) == (
        422,
        "idempotency_key_reused",
    )
    assert _problem(await _give(admin, key, url=other)) == (422, "idempotency_key_reused")
    assert await _available(admin) == 100_000


async def test_ayni_anahtar_ayni_anda_iki_alana_kredi_veremez(
    admin: AsyncClient, engine: AsyncEngine
) -> None:
    key = uuid.uuid4()
    urls = [f"/v1/admin/workspaces/{uuid.uuid4()}/credit-grants" for _ in range(5)]

    responses = await asyncio.gather(*(_give(admin, key, url=url) for url in urls))

    assert sorted(r.status_code for r in responses) == [201, 422, 422, 422, 422]
    assert await _count(engine, credit_grants) == 1


async def test_kapali_alana_kredi_verilmez(admin: AsyncClient, engine: AsyncEngine) -> None:
    await _close(engine)

    assert _problem(await _give(admin)) == (409, "workspace_closed")
    assert await _count(engine, credit_grants) == 0


@pytest.mark.parametrize(
    "changes",
    [
        {"amount_millicredits": 0},
        {"amount_millicredits": 10_000_001},
        {"amount_millicredits": 1.0},
        {"note": ""},
        {"note": "a" * 501},
        {"note": "a\x00b"},
        {"expires_at": "2026-01-01T00:00:00Z"},
        {"expires_at": "2099-01-01T00:00:00"},
        {"expires_at": "9999-12-31T23:59:59-12:00"},
        {"expires_at": 4_070_908_800},
    ],
    ids=[
        "tutar sıfır",
        "10.000 krediden fazla",
        "ondalıklı tutar",
        "boş not",
        "uzun not",
        "notta NUL",
        "süresi geçmiş",
        "saat dilimi yok",
        "çok ileri tarih",
        "tarih yerine sayı",
    ],
)
async def test_gecersiz_kredi_reddedilir(
    admin: AsyncClient, engine: AsyncEngine, changes: dict[str, Any]
) -> None:
    response = await _give(admin, **changes)

    assert _problem(response) == (422, "validation_failed")
    assert response.json()["errors"][0]["field"] == next(iter(changes))
    assert await _count(engine, credit_grants) == 0


async def test_anahtarsiz_istek_reddedilir(admin: AsyncClient) -> None:
    assert _problem(await admin.post(GRANTS, json=BODY)) == (422, "validation_failed")


async def test_geri_alinan_kredi_bakiyeden_duser(admin: AsyncClient) -> None:
    grant = (await _give(admin)).json()["id"]

    response = await _revoke(admin, grant)

    assert response.status_code == 200
    assert response.json() | {"id": None, "created_at": None} == {
        "id": None,
        "type": "revoke",
        "amount_millicredits": -100_000,
        "grant_id": grant,
        "source": "adjustment",
        "remaining_millicredits": None,
        "spent_on": None,
        "note": "Yanlış hesap",
        "expires_at": None,
        "created_at": None,
    }
    assert await _available(admin) == 0


async def test_ayni_anda_gelen_geri_almalardan_biri_gecer(admin: AsyncClient) -> None:
    grant = (await _give(admin)).json()["id"]
    await _give(admin)

    responses = await asyncio.gather(*(_revoke(admin, grant) for _ in range(5)))

    assert sorted(r.status_code for r in responses) == [200, 409, 409, 409, 409]
    assert await _available(admin) == 100_000


async def test_geri_alma_rezerve_dokunmaz(admin: AsyncClient, engine: AsyncEngine) -> None:
    grant = (await _give(admin)).json()["id"]
    await _reserve(engine, 30_000, is_free=False)

    assert (await _revoke(admin, grant)).json()["amount_millicredits"] == -70_000
    assert (await admin.get(CREDITS)).json() == {
        "available_millicredits": 0,
        "reserved_millicredits": 30_000,
        "credits_per_usd": 1000,
        "next_expiry": None,
    }
    assert _problem(await _revoke(admin, grant)) == (409, "nothing_to_revoke")


async def test_hos_geldin_kredisi_geri_alinabilir(admin: AsyncClient, engine: AsyncEngine) -> None:
    grant = await _old_grant(engine)
    await _reserve(engine, 20_000, is_free=True)

    assert (await _revoke(admin, grant)).json()["amount_millicredits"] == -480_000


async def test_suresi_dolan_kredi_geri_alinmaz(admin: AsyncClient, engine: AsyncEngine) -> None:
    grant = await _old_grant(engine, expires_at=NOW - timedelta(days=1))
    await _give(admin)

    assert _problem(await _revoke(admin, grant)) == (409, "nothing_to_revoke")


async def test_kapali_alanin_kredisi_geri_alinmaz(admin: AsyncClient, engine: AsyncEngine) -> None:
    grant = (await _give(admin)).json()["id"]
    await _close(engine)

    assert _problem(await _revoke(admin, grant)) == (409, "nothing_to_revoke")


@pytest.mark.parametrize("source", ["pack", "subscription"])
async def test_satin_alinan_kredi_geri_alinmaz(
    admin: AsyncClient, engine: AsyncEngine, source: str
) -> None:
    grant = await _old_grant(engine, source=source)

    assert _problem(await _revoke(admin, grant)) == (409, "grant_not_revocable")
    assert await _available(admin) == 500_000


async def test_olmayan_kredi_geri_alinmaz(admin: AsyncClient) -> None:
    assert _problem(await _revoke(admin, str(uuid.uuid4()))) == (404, "not_found")


async def test_iki_islem_de_notu_olmadan_kayda_girer(admin: AsyncClient) -> None:
    grant = (await _give(admin)).json()["id"]
    await _revoke(admin, grant)

    response = await admin.get(LOGS)
    revoked, granted = response.json()["items"]

    assert (granted["action"], revoked["action"]) == ("credit.granted", "credit.revoked")
    assert granted["after"] == {
        "grant_id": grant,
        "amount_millicredits": 100_000,
        "expires_at": None,
    }
    assert revoked["after"] == {"grant_id": grant, "amount_millicredits": 100_000}
    for log in (granted, revoked):
        assert (log["target_type"], log["target_id"]) == ("workspace", WORKSPACE)
        assert (log["actor_user_id"], log["actor_roles"]) == (ADMIN, ["admin", "user"])
    assert "Ayşe" not in response.text
    assert "Yanlış" not in response.text


async def test_yonetici_olmayan_403_alir(member: AsyncClient) -> None:
    responses = [await _give(member), await _revoke(member, ADMIN), await member.get(LOGS)]

    assert [_problem(r) for r in responses] == [(403, "forbidden")] * 3
