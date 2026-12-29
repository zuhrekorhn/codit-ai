"""Üyeliğe kabul edilmeyenlerin PostgreSQL'deki listesi (ports/rejected_signups.py)."""

from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncEngine

from account_service.adapters.tables import rejected_signups


class SqlRejectedSignups:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def add(self, subject: str) -> None:
        again = insert(rejected_signups).values(keycloak_sub=subject)
        async with self._engine.begin() as connection:
            await connection.execute(
                again.on_conflict_do_update(
                    index_elements=[rejected_signups.c.keycloak_sub],
                    set_={"rejected_at": func.now()},
                )
            )

    async def older_than(self, age: timedelta, limit: int) -> list[str]:
        old = (
            select(rejected_signups.c.keycloak_sub)
            .where(rejected_signups.c.rejected_at < func.now() - age)
            .order_by(rejected_signups.c.rejected_at)
            .limit(limit)
        )
        async with self._engine.connect() as connection:
            return list((await connection.execute(old)).scalars())

    async def forget(self, subject: str) -> None:
        async with self._engine.begin() as connection:
            await connection.execute(
                delete(rejected_signups).where(rejected_signups.c.keycloak_sub == subject)
            )
