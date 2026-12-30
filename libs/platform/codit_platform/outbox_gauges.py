"""Giden kutusunun (tbl_outbox) ölçümleri: kaç olay bekliyor, en eskisi ne kadar gecikti?"""

import asyncio
from dataclasses import dataclass

from sqlalchemy import Table, case, func, select
from sqlalchemy.ext.asyncio import AsyncEngine

from codit_platform.gauges import LatestGauge
from codit_platform.worker import run_every

INTERVAL_SECONDS = 30.0
TURN_SECONDS = 10.0
# Üst üste iki okuma kaçarsa eski sayı gönderilmez.
_MAX_AGE = 3 * INTERVAL_SECONDS

_events = LatestGauge(
    "codit.outbox.events",
    unit="{event}",
    description="Gönderilmemiş olay sayısı. held: servisin bilerek beklettiği olaylar.",
    max_age=_MAX_AGE,
)
_delay = LatestGauge(
    "codit.outbox.oldest_delay",
    unit="s",
    description="Gönderilmesi gereken en eski olayın gecikmesi.",
    max_age=_MAX_AGE,
)


@dataclass(frozen=True)
class OutboxCounts:
    waiting: int
    held: int
    oldest_delay_seconds: float


async def count_outbox(engine: AsyncEngine, table: Table) -> OutboxCounts:
    """Ölçümler de GET /status ucu da kutuyu bununla sayar."""
    columns = table.c
    # Hiç denenmemiş olayın zamanı gelmediyse onu servis bekletiyordur, ör. chat harcamayı öğrenene
    # kadar. Denenmiş olay ise gidemediği için bekler.
    held = (columns.attempts == 0) & (columns.next_attempt_at > func.now())
    due_at = case((columns.attempts == 0, columns.next_attempt_at), else_=columns.created_at)
    oldest = func.min(due_at).filter(~held)
    query = select(
        func.count().filter(~held),
        func.count().filter(held),
        func.coalesce(func.extract("epoch", func.now() - oldest), 0),
    ).where(columns.published_at.is_(None))
    async with engine.connect() as connection:
        waiting, held_count, seconds = (await connection.execute(query)).one()
    return OutboxCounts(waiting, held_count, float(seconds))


async def read_outbox(
    engine: AsyncEngine,
    table: Table,
    *,
    events: LatestGauge = _events,
    delay: LatestGauge = _delay,
) -> None:
    counts = await count_outbox(engine, table)
    events.set(counts.waiting, {"state": "waiting"})
    events.set(counts.held, {"state": "held"})
    delay.set(counts.oldest_delay_seconds)


async def run_outbox_gauges(engine: AsyncEngine, table: Table, stop: asyncio.Event) -> None:
    """stop işaretlenene kadar kutuyu ölçer. Olay yayınlayan servisin worker'ı çalıştırır."""
    await run_every(
        INTERVAL_SECONDS,
        lambda: read_outbox(engine, table),
        stop,
        name="outbox_gauges",
        turn_timeout=TURN_SECONDS,
    )
