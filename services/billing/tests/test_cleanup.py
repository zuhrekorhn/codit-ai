"""Saatlik iş: gerçek PostgreSQL ile, worker'ın çalıştırdığı adımlarla."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from codit_platform.cleanup import clean_up
from sqlalchemy import Table, insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

from billing_service.adapters import cleanup
from billing_service.adapters.tables import (
    credit_grants,
    credit_reservations,
    credit_transactions,
    deleted_accounts,
    idempotency_keys,
    spendings,
)

pytestmark = pytest.mark.anyio

WORKSPACE = uuid.uuid4()
NOW = datetime.now(UTC)
HOUR = timedelta(hours=1)


async def _add(engine: AsyncEngine, table: Table, **values: Any) -> None:
    async with engine.begin() as connection:
        await connection.execute(insert(table).values(values))


async def _grant(engine: AsyncEngine, expired: timedelta | None, **changes: Any) -> uuid.UUID:
    """expired kadar önce süresi dolmuş 100 kredi. None ise süresiz."""
    values = {
        "id": uuid.uuid4(),
        "workspace_id": WORKSPACE,
        "source": "adjustment",
        "amount_millicredits": 100_000,
        "granted_at": NOW - 100 * HOUR,
        "expires_at": None if expired is None else NOW - expired,
    } | changes
    await _add(engine, credit_grants, **values)
    return uuid.UUID(str(values["id"]))


async def _reservation(engine: AsyncEngine, expired: timedelta, **changes: Any) -> None:
    values = {
        "workspace_id": WORKSPACE,
        "source": "chat",
        "ref_id": uuid.uuid4(),
        "is_free": False,
        "estimated_millicredits": 1,
        "status": "open",
        "created_at": NOW - 100 * HOUR,
        "expires_at": NOW - expired,
    }
    await _add(engine, credit_reservations, **(values | changes))


async def _running_answer(engine: AsyncEngine, workspace_id: uuid.UUID, started: timedelta) -> None:
    """started kadar önce başlamış ve sonucu henüz gelmemiş cevap. Rezervinin süresi dolmuş."""
    await _add(
        engine,
        spendings,
        source="chat",
        ref_id=uuid.uuid4(),
        workspace_id=workspace_id,
        day=NOW.date(),
        is_free=False,
        estimated_cost=1,
        counted_cost=1,
        status="open",
        created_at=NOW - started,
        expires_at=NOW - started + timedelta(minutes=15),
    )


async def _clean(engine: AsyncEngine) -> None:
    async with asyncio.timeout(20):
        await clean_up(cleanup.cleanup_steps(engine), asyncio.Event())


async def _rows(engine: AsyncEngine, table: Table) -> list[dict[str, Any]]:
    async with engine.connect() as connection:
        return [dict(row) for row in (await connection.execute(select(table))).mappings()]


async def _expired(engine: AsyncEngine) -> dict[uuid.UUID, int]:
    rows = await _rows(engine, credit_transactions)
    return {row["grant_id"]: row["amount_millicredits"] for row in rows if row["type"] == "expire"}


async def test_yalnizca_suresi_dolan_acik_rezerv_kapanir(engine: AsyncEngine) -> None:
    await _reservation(engine, HOUR)
    await _reservation(engine, -HOUR)
    await _reservation(engine, HOUR, status="cancelled", closed_at=NOW - 2 * HOUR)

    await _clean(engine)

    rows = await _rows(engine, credit_reservations)
    assert {row["expires_at"] > NOW: row["status"] for row in rows if row["closed_at"] is None} == {
        True: "open"
    }
    assert sorted(row["status"] for row in rows) == ["cancelled", "expired", "open"]


async def test_suresi_dolan_kredinin_kalani_bir_kez_dusulur(engine: AsyncEngine) -> None:
    grant = await _grant(engine, 3 * HOUR)
    await _add(
        engine,
        credit_transactions,
        workspace_id=WORKSPACE,
        grant_id=grant,
        type="revoke",
        amount_millicredits=-30_000,
    )
    await _grant(engine, None)

    await _clean(engine)
    await _clean(engine)

    assert await _expired(engine) == {grant: -70_000}
    assert len(await _rows(engine, credit_transactions)) == 2


async def test_sonucu_beklenen_cevabin_kredisi_kapatilmaz(engine: AsyncEngine) -> None:
    await _grant(engine, 3 * HOUR)
    await _running_answer(engine, WORKSPACE, 4 * HOUR)
    # Bu alandaki cevap, kredinin süresi dolduktan sonra başladı. Krediyi kullanamaz.
    other = uuid.uuid4()
    unused = await _grant(engine, 3 * HOUR, workspace_id=other)
    await _running_answer(engine, other, 2 * HOUR)

    await _clean(engine)

    assert (await _expired(engine)).keys() == {unused}


async def test_bekleyen_alanlar_digerlerinin_sirasini_kapatmaz(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cleanup, "WORKSPACE_BATCH", 2)
    for _ in range(5):
        waiting = uuid.uuid4()
        await _grant(engine, 3 * HOUR, workspace_id=waiting)
        await _running_answer(engine, waiting, 4 * HOUR)
    ready = {await _grant(engine, 3 * HOUR, workspace_id=uuid.uuid4()) for _ in range(5)}

    await _clean(engine)

    assert (await _expired(engine)).keys() == ready


async def test_eski_kayitlar_silinir(engine: AsyncEngine) -> None:
    grant = await _grant(engine, None)
    for age in (timedelta(hours=23), timedelta(hours=25)):
        key = {"scope_id": uuid.uuid4(), "key": uuid.uuid4(), "request_hash": b"x"}
        await _add(engine, idempotency_keys, grant_id=grant, created_at=NOW - age, **key)
    for days in (6, 8):
        await _add(
            engine,
            spendings,
            source="chat",
            ref_id=uuid.uuid4(),
            workspace_id=WORKSPACE,
            day=NOW.date(),
            is_free=False,
            estimated_cost=days,
            counted_cost=days,
            status="open",
            created_at=NOW - timedelta(days=days),
            expires_at=NOW,
        )

    await _clean(engine)

    assert len(await _rows(engine, idempotency_keys)) == 1
    assert [row["counted_cost"] for row in await _rows(engine, spendings)] == [6]


async def test_silinen_hesabin_mesaj_numaralari_7_gun_sonra_kalkar(engine: AsyncEngine) -> None:
    settled = {
        "status": "settled",
        "actual_millicredits": 1,
        "uncovered_millicredits": 0,
        "closed_at": NOW,
    }
    recent, living = uuid.uuid4(), uuid.uuid4()
    for workspace_id in (WORKSPACE, recent, living):
        await _reservation(engine, HOUR, workspace_id=workspace_id, **settled)
    # Cevabı süren rezervin numarası kalkarsa sonucu eşleşmez.
    await _reservation(engine, -HOUR)
    for workspace_id, days in ((WORKSPACE, 8), (recent, 6)):
        await _add(
            engine,
            deleted_accounts,
            workspace_id=workspace_id,
            user_id=uuid.uuid4(),
            deleted_at=NOW - timedelta(days=days),
        )

    await _clean(engine)

    rows = await _rows(engine, credit_reservations)
    forgotten = [(r["workspace_id"], r["status"]) for r in rows if r["ref_id"] is None]
    assert forgotten == [(WORKSPACE, "settled")]
