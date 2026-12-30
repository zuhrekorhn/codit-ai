"""Her servisin açtığı GET /status ucu: veritabanı, Redis ve giden kutusu ne durumda?

Panelin Sistem sağlığı sayfası için usage onu okur (ADR 0023). /ready'den farkı, bir parça kapalı
olsa da 200 dönüp hangisinin kapalı olduğunu söylemesi. Traefik onu dışarıya açmaz.
"""

import asyncio
import logging
from collections.abc import Awaitable
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import Table
from sqlalchemy.ext.asyncio import AsyncEngine

from codit_platform.outbox_gauges import count_outbox
from codit_platform.ready import TIMEOUT_SECONDS, ask_database, ask_redis, is_reachable

logger = logging.getLogger(__name__)

type Reached = Literal["ok", "unreachable"]


class OutboxStatus(BaseModel):
    waiting: int
    held: int
    oldest_delay_seconds: int


class StatusResponse(BaseModel):
    database: Reached
    # Servis Redis kullanmıyorsa boş.
    redis: Reached | None
    publishes_events: bool
    # Giden kutusu yoksa ya da okunamadıysa boş.
    outbox: OutboxStatus | None


def status_router(
    engine: AsyncEngine, *, redis_url: str | None = None, outbox: Table | None = None
) -> APIRouter:
    """redis_url'i Redis kullanan, outbox'ı olay yayınlayan servis verir."""
    router = APIRouter()

    @router.get("/status", include_in_schema=False)
    async def status() -> StatusResponse:
        # Üçü birlikte sorulur, cevap en geç tek bir sorunun süresinde hazır olur.
        database, redis, counts = await asyncio.gather(
            _reached("database", ask_database(engine)),
            _reached("redis", ask_redis(redis_url)) if redis_url is not None else _nothing(),
            _read(engine, outbox) if outbox is not None else _nothing(),
        )
        return StatusResponse(
            database=database,
            redis=redis,
            publishes_events=outbox is not None,
            outbox=counts,
        )

    return router


async def _reached(dependency: str, question: Awaitable[None]) -> Reached:
    return "ok" if await is_reachable(dependency, question) else "unreachable"


async def _read(engine: AsyncEngine, table: Table) -> OutboxStatus | None:
    try:
        async with asyncio.timeout(TIMEOUT_SECONDS):
            counts = await count_outbox(engine, table)
    except Exception as error:
        logger.warning("status.outbox_unreadable", extra={"error_type": type(error).__name__})
        return None
    return OutboxStatus(
        waiting=counts.waiting,
        held=counts.held,
        oldest_delay_seconds=int(counts.oldest_delay_seconds),
    )


async def _nothing() -> None:
    return None
