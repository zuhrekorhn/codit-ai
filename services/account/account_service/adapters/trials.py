"""Deneme oturumlarının PostgreSQL'deki kaydı (ports/trials.py'deki TrialSessions)."""

import uuid
from datetime import datetime

from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from account_service.adapters.tables import trial_messages, trial_sessions
from account_service.domain.trial import TrialUsage, Visitor


class SqlTrialSessions:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def add(self, session_id: uuid.UUID, visitor: Visitor, now: datetime) -> None:
        async with AsyncSession(self._engine) as session, session.begin():
            await session.execute(
                insert(trial_sessions).values(
                    id=session_id,
                    ip_hash=visitor.ip_hash,
                    device_hash=visitor.device_hash,
                    created_at=now,
                )
            )

    async def usage(self, visitor: Visitor, since: datetime) -> TrialUsage:
        async with AsyncSession(self._engine) as session:
            return await _usage(session, visitor, since)


async def _usage(session: AsyncSession, visitor: Visitor, since: datetime) -> TrialUsage:
    count = func.count()
    query = (
        select(
            count.filter(trial_sessions.c.device_hash == visitor.device_hash),
            count.filter(trial_sessions.c.ip_hash == visitor.ip_hash),
            count,
        )
        .select_from(trial_messages.join(trial_sessions))
        .where(trial_messages.c.created_at >= since, trial_messages.c.retry_of.is_(None))
    )
    device, ip, total = (await session.execute(query)).one()
    return TrialUsage(device, ip, total)
