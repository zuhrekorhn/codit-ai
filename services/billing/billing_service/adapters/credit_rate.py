"""Kredi oranının PostgreSQL'deki hali (ports/credit_rate.py)."""

from codit_platform.audit import write_audit_log
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession

from billing_service.adapters.tables import audit_logs, credit_rate
from billing_service.domain.credit_rate import CreditRateChangedError, CreditsPerUsd
from billing_service.domain.manual_credit import Actor


class SqlCreditRateSettings:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def read(self) -> CreditsPerUsd:
        async with self._engine.connect() as connection:
            return await _read(connection)

    async def change(self, actor: Actor, rate: CreditsPerUsd) -> CreditsPerUsd:
        async with AsyncSession(self._engine) as session, session.begin():
            connection = await session.connection()
            # Aynı anda iki yönetici değiştirirse kayıttaki eski değer yine doğru olur.
            before = await _read(connection, for_update=True)
            await connection.execute(update(credit_rate).values(credits_per_usd=rate))
            await write_audit_log(
                session,
                audit_logs,
                actor_user_id=actor.user_id,
                actor_roles=actor.roles,
                action="credit_rate.updated",
                target_type="credit_rate",
                target_id="1",
                before={"credits_per_usd": before},
                after={"credits_per_usd": rate},
            )
        return rate


async def check_rate(connection: AsyncConnection, seen: CreditsPerUsd) -> None:
    """Yöneticinin gördüğü oran hâlâ geçerli mi? Transaction bitene kadar oran değişemez."""
    query = select(credit_rate.c.credits_per_usd).with_for_update(read=True)
    if (await connection.execute(query)).scalar_one() != seen:
        raise CreditRateChangedError


async def _read(connection: AsyncConnection, *, for_update: bool = False) -> CreditsPerUsd:
    query = select(credit_rate.c.credits_per_usd)
    if for_update:
        query = query.with_for_update()
    rate: CreditsPerUsd = (await connection.execute(query)).scalar_one()
    return rate
