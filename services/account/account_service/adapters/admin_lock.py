"""Yönetici kilidi PostgreSQL'de durur (ports/admin_lock.py arayüzünün gerçek hali)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine

# Değerin bir anlamı yok, yalnızca account veritabanındaki başka bir advisory kilitle
# (adapters/trials.py) aynı olmamalı.
ADMIN_LOCK = 305_001


class SqlAdminLock:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    @asynccontextmanager
    async def hold(self) -> AsyncIterator[None]:
        # Kilit transaction bitince, süreç çökerse de bağlantı kopunca kendiliğinden açılır.
        async with self._engine.begin() as connection:
            await connection.execute(select(func.pg_advisory_xact_lock(ADMIN_LOCK)))
            yield

    @asynccontextmanager
    async def try_hold(self) -> AsyncIterator[bool]:
        async with self._engine.begin() as connection:
            taken = await connection.scalar(select(func.pg_try_advisory_xact_lock(ADMIN_LOCK)))
            yield bool(taken)
