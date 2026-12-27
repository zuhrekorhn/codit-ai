"""Rezerv açma ucu: gerçek uygulama ve PostgreSQL ile."""

import asyncio
import uuid
from collections import Counter
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx2 import AsyncClient, Response
from sqlalchemy import Table, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncEngine

from billing_service.adapters.credit_ledger import SqlCreditLedger
from billing_service.adapters.tables import (
    credit_grants,
    credit_reservations,
    deleted_accounts,
    spendings,
)
from billing_service.adapters.workspace import lock_workspace
from billing_service.domain.credits import Credits

pytestmark = pytest.mark.anyio

type SignIn = Callable[..., AbstractAsyncContextManager[AsyncClient]]

URL = "/internal/reservations"
WORKSPACE = uuid.UUID("018f0000-0000-7000-8000-000000000002")
# 100 kredi.
COST = 10_000_000
GUEST = {"workspace_id": None, "trial_session_id": str(uuid.uuid4())}


def _body(**changes: Any) -> dict[str, Any]:
    return {
        "source": "chat",
        "ref_id": str(uuid.uuid4()),
        "workspace_id": str(WORKSPACE),
        "trial_session_id": None,
        "kind": None,
        "estimated_cost": COST,
        "max_duration_seconds": 300,
    } | changes


async def _reserve(client: AsyncClient, **changes: Any) -> Response:
    return await client.post(URL, json=_body(**changes))


async def _give(engine: AsyncEngine, millicredits: int, **changes: Any) -> None:
    values = {
        "workspace_id": WORKSPACE,
        "source": "adjustment",
        "amount_millicredits": millicredits,
        "granted_at": datetime.now(UTC) - timedelta(days=1),
    }
    async with engine.begin() as connection:
        await connection.execute(insert(credit_grants).values(values | changes))


async def _close(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            insert(deleted_accounts).values(workspace_id=WORKSPACE, user_id=uuid.uuid4())
        )


async def _credits(engine: AsyncEngine) -> Credits:
    return await SqlCreditLedger(engine).credits(WORKSPACE)


async def _rows(engine: AsyncEngine, table: Table) -> list[dict[str, Any]]:
    async with engine.connect() as connection:
        return [dict(row) for row in (await connection.execute(select(table))).mappings()]


def _problem(response: Response) -> tuple[int, str]:
    return response.status_code, response.json()["code"]


async def test_rezerv_krediyi_ayirir(chat: AsyncClient, engine: AsyncEngine) -> None:
    ref_id = str(uuid.uuid4())

    response = await _reserve(chat, ref_id=ref_id)

    assert response.status_code == 200
    [reservation] = await _rows(engine, credit_reservations)
    [spending] = await _rows(engine, spendings)
    assert response.json()["reservation_id"] == str(reservation["id"])
    assert (str(reservation["ref_id"]), reservation["status"]) == (ref_id, "open")
    assert reservation["estimated_millicredits"] == 100_000
    assert reservation["expires_at"] - reservation["created_at"] == timedelta(minutes=15)
    assert (spending["estimated_cost"], spending["counted_cost"]) == (COST, COST)
    assert spending["expires_at"] == reservation["expires_at"]
    # Yeni üyenin 500 kredisi ilk istekte yazıldı.
    credits_ = await _credits(engine)
    assert (credits_.available, credits_.reserved) == (400_000, 100_000)


async def test_kredi_yetmezse_yalnizca_hos_geldin_kredisi_yazilir(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    response = await _reserve(chat, estimated_cost=50_000_001)

    assert _problem(response) == (402, "insufficient_credit")
    assert response.json()["available_cost"] == 50_000_000
    assert response.json()["required_cost"] == 50_000_001
    [grant] = await _rows(engine, credit_grants)
    assert (grant["source"], grant["amount_millicredits"]) == ("trial", 500_000)
    assert [await _rows(engine, t) for t in (credit_reservations, spendings)] == [[], []]


async def test_ayni_anda_20_istekten_yalnizca_kredinin_yettigi_kadari_gecer(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    responses = await asyncio.gather(*(_reserve(chat) for _ in range(20)))

    # 500 kredi, 100'er kredilik 5 isteğe yeter.
    assert Counter(r.status_code for r in responses) == {200: 5, 402: 15}
    credits_ = await _credits(engine)
    assert (credits_.available, credits_.reserved) == (0, 500_000)


async def test_ayni_istek_ayni_anda_gelince_tek_rezerv_acilir(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    ref_id = str(uuid.uuid4())

    responses = await asyncio.gather(*(_reserve(chat, ref_id=ref_id) for _ in range(10)))

    assert {r.status_code for r in responses} == {200}
    assert len({r.text for r in responses}) == 1
    assert (await _credits(engine)).reserved == 100_000


async def test_tekrar_gelen_istek_kredi_bitse_de_alan_kapansa_da_ilk_cevabi_alir(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    first = _body(estimated_cost=50_000_000)
    response = await chat.post(URL, json=first)
    assert _problem(await _reserve(chat)) == (402, "insufficient_credit")
    await _close(engine)

    assert (await chat.post(URL, json=first)).json() == response.json()
    assert _problem(await _reserve(chat)) == (409, "workspace_closed")


@pytest.mark.parametrize(
    "changes",
    [
        {"workspace_id": str(uuid.uuid4())},
        GUEST,
        {"estimated_cost": COST + 1},
        {"max_duration_seconds": 301},
    ],
    ids=["alan", "misafir", "tutar", "süre"],
)
async def test_ayni_kimlik_farkli_istekle_gelirse_reddedilir(
    chat: AsyncClient, engine: AsyncEngine, changes: dict[str, Any]
) -> None:
    first = _body()
    await chat.post(URL, json=first)

    assert _problem(await chat.post(URL, json=first | changes)) == (409, "reservation_conflict")
    # Reddedilen alana hoş geldin kredisi de yazılmadı.
    assert len(await _rows(engine, credit_grants)) == 1


async def test_ayni_kimlik_ayni_anda_baska_sahiplerden_gelirse_biri_gecer(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    ref_id = str(uuid.uuid4())
    owners: list[dict[str, Any]] = [{"workspace_id": str(uuid.uuid4())} for _ in range(4)]

    responses = await asyncio.gather(
        *(_reserve(chat, ref_id=ref_id, **owner) for owner in [*owners, GUEST])
    )

    assert Counter(r.status_code for r in responses) == {200: 1, 409: 4}
    assert len(await _rows(engine, spendings)) == 1


async def test_kapali_alana_rezerv_acilmaz(chat: AsyncClient, engine: AsyncEngine) -> None:
    await _close(engine)

    assert _problem(await _reserve(chat)) == (409, "workspace_closed")
    assert await _rows(engine, credit_grants) == []


async def test_misafirin_kredi_rezervi_acilmaz(chat: AsyncClient, engine: AsyncEngine) -> None:
    body = _body(**GUEST)

    responses = [await chat.post(URL, json=body) for _ in range(2)]

    [spending] = await _rows(engine, spendings)
    assert [r.status_code for r in responses] == [200, 200]
    assert responses[0].json() == responses[1].json()
    assert responses[0].json()["reservation_id"] is None
    assert (spending["is_free"], spending["counted_cost"]) == (True, COST)
    assert await _rows(engine, credit_reservations) == []


@pytest.mark.parametrize(
    ("given", "is_free"), [(99_999, True), (100_000, False)], ids=["yetmiyor", "yetiyor"]
)
async def test_ucretli_kredisi_yetmeyen_mesaj_ucretsiz_sayilir(
    chat: AsyncClient, engine: AsyncEngine, given: int, is_free: bool
) -> None:
    await _give(engine, given)

    await _reserve(chat)

    assert [row["is_free"] for row in await _rows(engine, credit_reservations)] == [is_free]
    assert [row["is_free"] for row in await _rows(engine, spendings)] == [is_free]


async def test_suresi_dolan_rezerv_yeni_istegi_engellemez(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    await _reserve(chat, estimated_cost=50_000_000)
    past = datetime.now(UTC) - timedelta(hours=1)
    async with engine.begin() as connection:
        await connection.execute(
            update(credit_reservations).values(
                created_at=past, expires_at=past + timedelta(minutes=15)
            )
        )

    assert (await _reserve(chat)).status_code == 200


async def test_iptal_edilen_is_sonradan_harcama_bildirse_de_yeniden_acilmaz(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    body = _body()
    await chat.post(URL, json=body)
    async with engine.begin() as connection:
        await connection.execute(
            update(credit_reservations).values(status="cancelled", closed_at=func.now())
        )
        await connection.execute(update(spendings).values(status="reported", reported_cost=1))

    assert _problem(await chat.post(URL, json=body)) == (409, "reservation_cancelled")


async def test_kaydi_silinmis_eski_kimlik_yeniden_kullanilamaz(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    body = _body()
    await chat.post(URL, json=body)
    async with engine.begin() as connection:
        await connection.execute(spendings.delete())

    assert _problem(await chat.post(URL, json=body)) == (409, "reservation_conflict")
    assert await _rows(engine, spendings) == []


async def test_mesgul_alan_503_alir_baska_alan_beklemez(
    chat: AsyncClient, engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("billing_service.adapters.workspace.LOCK_TIMEOUT", "200ms")
    async with engine.begin() as connection:
        await lock_workspace(connection, WORKSPACE)

        busy, other = await asyncio.gather(
            _reserve(chat), _reserve(chat, workspace_id=str(uuid.uuid4()))
        )

    assert _problem(busy) == (503, "service_unavailable")
    assert other.status_code == 200
    assert (await _reserve(chat)).status_code == 200


@pytest.mark.parametrize(
    "changes",
    [
        {"estimated_cost": -1},
        {"estimated_cost": 100_000_000_001},
        {"estimated_cost": 1.0},
        {"estimated_cost": True},
        {"estimated_cost": "1"},
        {"max_duration_seconds": 0},
        {"max_duration_seconds": 3601},
        {"workspace_id": None},
        {"trial_session_id": str(uuid.uuid4())},
        {"kind": "image"},
        {"source": "media"},
        {"source": "media", "kind": "image"} | GUEST,
    ],
)
async def test_gecersiz_istek_reddedilir(
    chat: AsyncClient, engine: AsyncEngine, changes: dict[str, Any]
) -> None:
    assert _problem(await _reserve(chat, **changes)) == (422, "validation_failed")
    assert await _rows(engine, spendings) == []


async def test_servis_yalnizca_kendi_isi_icin_yer_ayirir(sign_in: SignIn) -> None:
    media = {"source": "media", "kind": "video", "max_duration_seconds": 1200}
    async with sign_in(service="media-jobs") as client:
        assert (await _reserve(client, **media)).status_code == 200
        assert _problem(await _reserve(client)) == (403, "forbidden")
    async with sign_in(service="chat") as client:
        assert _problem(await _reserve(client, **media)) == (403, "forbidden")
    async with sign_in(service="usage") as client:
        assert _problem(await _reserve(client)) == (403, "forbidden")


async def test_kullanici_rezerv_acamaz(admin: AsyncClient) -> None:
    assert _problem(await _reserve(admin)) == (403, "forbidden")


async def _cancel(client: AsyncClient, ref_id: str, source: str = "chat") -> Response:
    return await client.post(f"{URL}/cancel", json={"source": source, "ref_id": ref_id})


async def test_iptal_ayrilan_krediyi_hemen_geri_verir(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    kept, dropped = _body(), _body()
    await chat.post(URL, json=kept)
    await chat.post(URL, json=dropped)

    # Tekrar gelen iptal bir şey değiştirmez.
    responses = [await _cancel(chat, dropped["ref_id"]) for _ in range(2)]

    assert [(r.status_code, r.text) for r in responses] == [(204, "")] * 2
    credits_ = await _credits(engine)
    assert (credits_.available, credits_.reserved) == (400_000, 100_000)
    counted = {str(row["ref_id"]): row["counted_cost"] for row in await _rows(engine, spendings)}
    assert counted == {kept["ref_id"]: COST, dropped["ref_id"]: 0}
    assert _problem(await chat.post(URL, json=dropped)) == (409, "reservation_cancelled")


async def test_misafirin_yeri_de_geri_verilir(chat: AsyncClient, engine: AsyncEngine) -> None:
    body = _body(**GUEST)
    await chat.post(URL, json=body)

    assert (await _cancel(chat, body["ref_id"])).status_code == 204
    [spending] = await _rows(engine, spendings)
    assert (spending["status"], spending["counted_cost"]) == ("cancelled", 0)


async def test_rezervden_once_gelen_iptal_rezervi_actirmaz(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    body = _body()

    assert (await _cancel(chat, body["ref_id"])).status_code == 204
    assert _problem(await chat.post(URL, json=body)) == (409, "reservation_cancelled")
    assert _problem(await chat.post(URL, json=body | GUEST)) == (409, "reservation_cancelled")
    assert await _rows(engine, credit_reservations) == []


async def test_iptal_ile_rezerv_yarisinca_acik_yer_kalmaz(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    bodies = [_body(estimated_cost=1), _body(estimated_cost=1), _body(**GUEST)] * 4
    bodies = [body | {"ref_id": str(uuid.uuid4())} for body in bodies]

    await asyncio.gather(
        *(chat.post(URL, json=body) for body in bodies),
        *(_cancel(chat, body["ref_id"]) for body in bodies),
    )

    assert {row["status"] for row in await _rows(engine, spendings)} == {"cancelled"}
    assert {row["status"] for row in await _rows(engine, credit_reservations)} <= {"cancelled"}


async def test_kilit_bekleyen_rezerv_o_sirada_gelen_iptali_gorur(
    chat: AsyncClient, engine: AsyncEngine
) -> None:
    body = _body()
    async with engine.begin() as connection:
        await lock_workspace(connection, WORKSPACE)
        waiting = asyncio.create_task(chat.post(URL, json=body))
        await asyncio.sleep(0.5)
        assert not waiting.done()
        assert (await _cancel(chat, body["ref_id"])).status_code == 204

    assert _problem(await waiting) == (409, "reservation_cancelled")
    assert await _rows(engine, credit_reservations) == []


@pytest.mark.parametrize(
    ("reservation", "spending", "counted"),
    [
        ({"status": "expired"}, {}, 0),
        (
            {"status": "settled", "actual_millicredits": 9, "uncovered_millicredits": 0},
            {"status": "reported", "reported_cost": 900, "counted_cost": 900},
            900,
        ),
    ],
    ids=["süresi dolmuş", "kesinleşmiş"],
)
async def test_iptal_kapanmis_rezervi_degistirmez(
    chat: AsyncClient,
    engine: AsyncEngine,
    reservation: dict[str, Any],
    spending: dict[str, Any],
    counted: int,
) -> None:
    body = _body()
    await chat.post(URL, json=body)
    async with engine.begin() as connection:
        closed = update(credit_reservations).values(closed_at=func.now(), **reservation)
        await connection.execute(closed)
        if spending:
            await connection.execute(update(spendings).values(**spending))

    assert (await _cancel(chat, body["ref_id"])).status_code == 204

    [row] = await _rows(engine, credit_reservations)
    assert row["status"] == reservation["status"]
    assert [row["counted_cost"] for row in await _rows(engine, spendings)] == [counted]


async def test_servis_baskasinin_rezervini_iptal_edemez(chat: AsyncClient) -> None:
    response = await _cancel(chat, str(uuid.uuid4()), source="media")

    assert _problem(response) == (403, "forbidden")
