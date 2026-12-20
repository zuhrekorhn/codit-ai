"""Günlük harcama toplamları: gerçek olaylar ve gerçek PostgreSQL ile."""

import json
import uuid
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import pytest
from codit_platform.consumer import Outcome, process_event
from codit_platform.gauges import LatestGauge
from sqlalchemy import insert, update
from sqlalchemy.ext.asyncio import AsyncEngine

from billing_service.adapters.daily_costs import measure_daily_costs
from billing_service.adapters.reservations import SqlReservations
from billing_service.adapters.tables import credit_grants, processed_events, spendings
from billing_service.domain.daily_spending import SPENDING_TIMEZONE, spending_day
from billing_service.domain.reservation import ReservationRequest
from billing_service.worker import HANDLERS

pytestmark = pytest.mark.anyio

EXAMPLES = Path(__file__).parents[3] / "contracts" / "events" / "examples"
WORKSPACE = uuid.UUID("018f0000-0000-7000-8000-000000000002")
TRIAL = uuid.UUID("018f0000-0000-7000-8000-000000000003")


class _Sent(LatestGauge):
    """Gönderilecek değerleri gün ve türe göre tutar."""

    def __init__(self) -> None:
        self.values: dict[tuple[str, str], float] = {}

    def set(self, value: float, labels: Any = None) -> None:
        self.values[labels["day"], labels["kind"]] = value


async def _measure(engine: AsyncEngine) -> dict[str, dict[str, float]]:
    """Gün başına değerler. Sıfırlar yazılmaz, ama gün hep görünür."""
    costs, jobs = _Sent(), _Sent()
    await measure_daily_costs(engine, costs=costs, jobs=jobs)
    days: dict[str, dict[str, float]] = {}
    for prefix, sent in (("", costs), ("jobs_", jobs)):
        for (day, kind), value in sent.values.items():
            days.setdefault(day, {}).update({prefix + kind: value} if value else {})
    return days


def _day(back: int) -> date:
    return spending_day(datetime.now(UTC)) - timedelta(days=back)


async def _job(
    engine: AsyncEngine, finished_at: datetime, kind: str = "completed", **payload: Any
) -> uuid.UUID:
    ref_id, is_guest = uuid.uuid4(), payload.pop("is_guest", False)
    workspace_id, trial_id = (None, TRIAL) if is_guest else (WORKSPACE, None)
    await SqlReservations(engine).open(
        ReservationRequest("chat", ref_id, workspace_id, trial_id, None, 1_000, 300)
    )
    folder = EXAMPLES / f"message.{kind}.v1"
    event = json.loads(sorted(folder.glob("valid-member*.json"))[0].read_text(encoding="utf-8"))
    event |= {"event_id": str(uuid.uuid4()), "occurred_at": finished_at.isoformat()}
    event["payload"] |= {
        "message_id": str(ref_id),
        "workspace_id": None if is_guest else str(WORKSPACE),
        "trial_session_id": str(TRIAL) if is_guest else None,
        "platform_cost": 0,
        "cost_notes": [],
        **payload,
    }
    body = json.dumps(event).encode()
    assert await process_event(engine, processed_events, body, {}, HANDLERS) is Outcome.ACK
    return ref_id


def _at(back: int, hour: int, minute: int = 0) -> datetime:
    return datetime.combine(_day(back), time(hour, minute), SPENDING_TIMEZONE)


async def test_is_olmayan_gunler_de_sifir_gonderir_bugun_gonderilmez(engine: AsyncEngine) -> None:
    await _job(engine, datetime.now(UTC), cost=300)

    assert await _measure(engine) == {_day(back).isoformat(): {} for back in range(1, 6)}


async def test_gunun_toplamlari_cevabin_bittigi_gune_gore_istanbul_saatiyle(
    engine: AsyncEngine,
) -> None:
    async with engine.begin() as connection:
        await connection.execute(
            insert(credit_grants).values(
                workspace_id=WORKSPACE, source="adjustment", amount_millicredits=1_000
            )
        )
    # 250 mikro-cent 3 milikredi düşer. Platformun ödediği 50 krediye yansımaz.
    await _job(engine, _at(2, 0, 1), cost=250, platform_cost=50)
    # Hata veren cevap ve misafirin cevabı harcamadır, ama krediden düşmez.
    await _job(engine, _at(2, 23, 59), "failed", cost=10)
    await _job(engine, _at(2, 12), is_guest=True, reservation_id=None, cost=70)
    await _job(engine, _at(1, 0, 1), cost=100)
    # Altı gün öncesi pencerenin dışında kalır.
    await _job(engine, _at(6, 23, 59), cost=999)

    days = await _measure(engine)

    assert days[_day(2).isoformat()] == {
        "reported": 380,
        "credit": 300,
        "jobs_all": 3,
        "jobs_settled": 1,
    }
    assert days[_day(1).isoformat()] == {
        "reported": 100,
        "credit": 100,
        "jobs_all": 1,
        "jobs_settled": 1,
    }
    assert sum("reported" in values for values in days.values()) == 2


async def test_zamani_yazmayan_eski_is_acildigi_gunde_sayilir(engine: AsyncEngine) -> None:
    ref_id = await _job(engine, _at(1, 12), cost=100)
    async with engine.begin() as connection:
        await connection.execute(
            update(spendings)
            .where(spendings.c.ref_id == ref_id)
            .values(occurred_at=None, created_at=_at(3, 12))
        )

    assert (await _measure(engine))[_day(3).isoformat()]["reported"] == 100


async def test_kredinin_yetmedigi_kisim_ayrica_olculur(engine: AsyncEngine) -> None:
    # Hoş geldin kredisi bu tutara yetmez.
    await _job(engine, _at(1, 12), cost=100_000_000_000)

    values = (await _measure(engine))[_day(1).isoformat()]
    assert values["credit"] == values["reported"] == 100_000_000_000
    assert 0 < values["uncovered"] < values["credit"]
