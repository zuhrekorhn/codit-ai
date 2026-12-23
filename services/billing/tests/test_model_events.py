"""Yönlendirme ve sohbet özetinin harcaması: gerçek olaylar ve gerçek PostgreSQL ile."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from codit_platform.consumer import Outcome, process_event
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncEngine

from billing_service.adapters.daily_costs import _read
from billing_service.adapters.ledger_check import _checks
from billing_service.adapters.tables import daily_spending, processed_events, spendings
from billing_service.domain.daily_spending import spending_day
from billing_service.worker import HANDLERS

pytestmark = pytest.mark.anyio

EXAMPLE = Path(__file__).parents[3] / "contracts/events/examples/model.tried.v1/valid-answered.json"
NOW = datetime.now(UTC)


def _event(
    purpose: str | None, *, at: datetime = NOW, try_id: uuid.UUID | None = None, **payload: Any
) -> bytes:
    event = json.loads(EXAMPLE.read_text(encoding="utf-8"))
    event |= {"event_id": str(uuid.uuid4()), "occurred_at": at.isoformat()}
    event["payload"] |= {"try_id": str(try_id or uuid.uuid4()), **payload}
    if purpose is not None:
        event["payload"]["purpose"] = purpose
    return json.dumps(event).encode()


async def _send(engine: AsyncEngine, body: bytes) -> None:
    assert await process_event(engine, processed_events, body, {}, HANDLERS) is Outcome.ACK


async def _days(engine: AsyncEngine) -> dict[Any, tuple[int, int, int]]:
    column = daily_spending.c
    query = select(
        column.day, column.total_spent_cost, column.total_reserved_cost, column.free_spent_cost
    )
    async with engine.connect() as connection:
        return {day: tuple(rest) for day, *rest in await connection.execute(query)}


async def test_yonlendirme_ve_ozet_yalnizca_sitenin_toplamina_eklenir(engine: AsyncEngine) -> None:
    await _send(engine, _event("route", cost=5_000))
    await _send(engine, _event("summary", cost=900_000))

    assert await _days(engine) == {spending_day(NOW): (905_000, 0, 0)}


@pytest.mark.parametrize("purpose", ["try", "eval", "script", None])
async def test_yoneticinin_denemesi_kullanicilarin_sinirina_sayilmaz(
    engine: AsyncEngine, purpose: str | None
) -> None:
    await _send(engine, _event(purpose, cost=5_000))

    assert await _days(engine) == {}


async def test_tutar_istegin_yapildigi_gune_yazilir(engine: AsyncEngine) -> None:
    yesterday = NOW - timedelta(days=1)

    await _send(engine, _event("route", cost=5_000, at=yesterday))

    assert await _days(engine) == {spending_day(yesterday): (5_000, 0, 0)}


async def test_ayni_istek_iki_olayla_gelirse_bir_kez_sayilir(engine: AsyncEngine) -> None:
    try_id = uuid.uuid4()

    await _send(engine, _event("summary", cost=5_000, try_id=try_id))
    await _send(engine, _event("summary", cost=5_000, try_id=try_id))

    assert await _days(engine) == {spending_day(NOW): (5_000, 0, 0)}


async def test_tutari_bilinmeyen_istek_gunu_degistirmez(engine: AsyncEngine) -> None:
    await _send(engine, _event("route", cost=0, cost_notes=["cost_unknown"]))

    assert await _days(engine) == {}


async def test_defter_kontrolu_bu_harcamayi_kayma_saymaz(engine: AsyncEngine) -> None:
    await _send(engine, _event("summary", cost=5_000))

    async with engine.connect() as connection:
        assert (await connection.execute(_checks()["counter_drift"])).all() == []


async def test_usage_ile_karsilastirilan_toplama_girmez(engine: AsyncEngine) -> None:
    """usage aynı toplamda yönetici satırını dışarıda bırakıyor, iki taraf aynı kalmalı."""
    yesterday = NOW - timedelta(days=1)

    await _send(engine, _event("route", cost=5_000, at=yesterday))

    totals = (await _read(engine))[spending_day(yesterday)]
    assert (totals["reported"], totals["jobs"]) == (0, 0)


async def test_bozuk_olay_sayaci_degistirmez(engine: AsyncEngine) -> None:
    body = _event("route", cost="5000")

    assert await process_event(engine, processed_events, body, {}, HANDLERS) is not Outcome.ACK
    assert await _days(engine) == {}


async def test_eski_harcama_kaydi_dursa_da_yenisi_eklenir(engine: AsyncEngine) -> None:
    """Anahtar (source, ref_id) çiftidir, başka kaynağın aynı kimliği engel olmaz."""
    ref_id = uuid.uuid4()
    async with engine.begin() as connection:
        await connection.execute(
            insert(spendings).values(
                source="chat",
                ref_id=ref_id,
                workspace_id=uuid.uuid4(),
                day=spending_day(NOW),
                is_free=False,
                estimated_cost=0,
                counted_cost=0,
                status="open",
                expires_at=NOW,
            )
        )

    await _send(engine, _event("route", cost=5_000, try_id=ref_id))

    assert await _days(engine) == {spending_day(NOW): (5_000, 0, 0)}
